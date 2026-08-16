from __future__ import annotations

import json
from datetime import datetime, timezone
from decimal import Decimal

import pyodbc

from src.models.products import NormalizedProduct, ProductSpecification
from src.processing.deduplication import price_observation_changed, rating_observation_changed
from src.processing.normalization import normalize_specification_name


class MappingConflictError(RuntimeError):
    pass


class HubRepository:
    def resolve_brand(self, cursor: pyodbc.Cursor, brand_name: str) -> int:
        rows = cursor.execute(
            "SELECT brand_id FROM dbo.brands WHERE brand_name = ? AND is_active = 1", brand_name
        ).fetchall()
        if len(rows) != 1:
            raise LookupError(f"Expected one active brand named {brand_name!r}; found {len(rows)}")
        return int(rows[0][0])

    def resolve_source(self, cursor: pyodbc.Cursor, source_name: str) -> int:
        rows = cursor.execute(
            """
            SELECT source_id FROM dbo.data_sources
            WHERE source_name = ? AND source_type = 'retailer' AND is_active = 1 AND is_approved = 1
            """,
            source_name,
        ).fetchall()
        if len(rows) != 1:
            raise LookupError(f"Expected one approved active retailer source named {source_name!r}; found {len(rows)}")
        return int(rows[0][0])

    def resolve_category(self, cursor: pyodbc.Cursor, category_name: str) -> int:
        row = cursor.execute(
            "SELECT category_id FROM dbo.product_categories WHERE category_name = ? AND is_active = 1",
            category_name,
        ).fetchone()
        if row is None:
            raise LookupError(f"Seeded category not found: {category_name}")
        return int(row[0])

    def start_run(
        self, cursor: pyodbc.Cursor, source_id: int, collector_name: str, collector_version: str
    ) -> int:
        row = cursor.execute(
            """
            SET NOCOUNT ON;
            INSERT INTO dbo.collection_runs
                (source_id, collector_name, collector_version, run_status)
            VALUES (?, ?, ?, 'running');
            SELECT CAST(SCOPE_IDENTITY() AS BIGINT);
            """,
            source_id,
            collector_name,
            collector_version,
        ).fetchone()
        return int(row[0])

    def complete_run(
        self,
        cursor: pyodbc.Cursor,
        run_id: int,
        status: str,
        processed: int,
        succeeded: int,
        failed: int,
        error_message: str | None,
    ) -> None:
        cursor.execute(
            """
            UPDATE dbo.collection_runs
            SET run_status = ?, completed_at = SYSUTCDATETIME(), records_processed = ?,
                records_succeeded = ?, records_failed = ?, error_message = ?, updated_at = SYSUTCDATETIME()
            WHERE collection_run_id = ? AND run_status = 'running'
            """,
            status,
            processed,
            succeeded,
            failed,
            error_message,
            run_id,
        )

    def ingest_product(
        self,
        cursor: pyodbc.Cursor,
        product: NormalizedProduct,
        brand_id: int,
        source_id: int,
        run_id: int,
    ) -> None:
        category_id = self.resolve_category(cursor, product.category_name)
        listing_match = self._find_listing(cursor, source_id, product.source_product_id, product.canonical_url)
        if listing_match:
            product_id = int(listing_match[1])
            existing_brand_id = int(listing_match[2])
            if existing_brand_id != brand_id:
                raise MappingConflictError("Existing Lowe's listing belongs to a different brand")
        else:
            product_id = self._resolve_product(cursor, product, brand_id)
            if product_id is None:
                product_id = self._insert_product(cursor, product, brand_id, category_id)

        self._enrich_product(cursor, product_id, product)
        sku_id = self._upsert_sku(cursor, product_id, product)
        listing_id = self._upsert_listing(cursor, product_id, source_id, product, listing_match)
        if sku_id is not None:
            self._upsert_listing_sku(cursor, listing_id, sku_id, product_id, source_id, run_id)
        self._append_price_if_changed(cursor, listing_id, product, run_id)
        self._append_rating_if_changed(cursor, listing_id, product, run_id)
        for specification in product.specifications:
            self._append_specification_if_changed(
                cursor, product_id, category_id, source_id, listing_id, run_id, product, specification
            )

    def queue_manual_review(
        self,
        cursor: pyodbc.Cursor,
        product: NormalizedProduct,
        reason: str,
        listing_id: int | None = None,
    ) -> None:
        reference = product.source_product_id or product.canonical_url
        existing = cursor.execute(
            """
            SELECT TOP (1) manual_review_queue_id
            FROM dbo.manual_review_queue WITH (UPDLOCK, HOLDLOCK)
            WHERE queue_type = 'product_mapping' AND queue_status IN ('new', 'assigned')
              AND entity_type = 'lowes_product' AND entity_reference = ?
            """,
            reference,
        ).fetchone()
        if existing:
            return
        notes = json.dumps(
            {
                "title": product.title,
                "url": product.canonical_url,
                "model_number": product.normalized_model_number,
                "manufacturer_sku": product.normalized_manufacturer_sku,
                "gtin": product.gtin,
            },
            ensure_ascii=False,
        )
        cursor.execute(
            """
            INSERT INTO dbo.manual_review_queue
                (queue_type, listing_id, entity_type, entity_reference, reason, priority, notes)
            VALUES ('product_mapping', ?, 'lowes_product', ?, ?, 3, ?)
            """,
            listing_id,
            reference,
            reason[:2000],
            notes,
        )

    def _find_listing(
        self, cursor: pyodbc.Cursor, source_id: int, source_product_id: str | None, url: str
    ) -> tuple[int, int, int] | None:
        rows = cursor.execute(
            """
            SELECT DISTINCT pl.listing_id, pl.product_id, p.brand_id
            FROM dbo.product_listings AS pl WITH (UPDLOCK, HOLDLOCK)
            INNER JOIN dbo.products AS p ON p.product_id = pl.product_id
            WHERE pl.source_id = ? AND
                ((? IS NOT NULL AND pl.source_product_id = ?)
                 OR pl.listing_url_hash = HASHBYTES('SHA2_256', CONVERT(nvarchar(max), ?)))
            """,
            source_id,
            source_product_id,
            source_product_id,
            url,
        ).fetchall()
        identities = {(int(row[0]), int(row[1]), int(row[2])) for row in rows}
        if len(identities) > 1:
            raise MappingConflictError("Lowe's item ID and URL resolve to different existing listings")
        return next(iter(identities)) if identities else None

    def _resolve_product(self, cursor: pyodbc.Cursor, product: NormalizedProduct, brand_id: int) -> int | None:
        identifiers: list[tuple[str, str]] = []
        if product.gtin:
            identifiers.append(("sku.gtin", product.gtin))
        if product.normalized_model_number:
            identifiers.append(("model", product.normalized_model_number))
        if product.normalized_manufacturer_sku:
            identifiers.append(("manufacturer_sku", product.normalized_manufacturer_sku))

        matches: set[int] = set()
        for identifier_type, identifier in identifiers:
            if identifier_type == "sku.gtin":
                rows = cursor.execute(
                    """
                    SELECT ps.product_id, p.brand_id FROM dbo.product_skus AS ps WITH (UPDLOCK, HOLDLOCK)
                    INNER JOIN dbo.products AS p ON p.product_id = ps.product_id
                    WHERE ps.gtin = ?
                    """,
                    identifier,
                ).fetchall()
                if any(int(row[1]) != brand_id for row in rows):
                    raise MappingConflictError("GTIN already belongs to a product under another brand")
            elif identifier_type == "manufacturer_sku":
                rows = cursor.execute(
                    """
                    SELECT ps.product_id FROM dbo.product_skus AS ps WITH (UPDLOCK, HOLDLOCK)
                    INNER JOIN dbo.products AS p ON p.product_id = ps.product_id
                    WHERE ps.manufacturer_sku = ? AND p.brand_id = ?
                    """,
                    identifier,
                    brand_id,
                ).fetchall()
            else:
                rows = cursor.execute(
                    """
                    SELECT product_id FROM dbo.products WITH (UPDLOCK, HOLDLOCK)
                    WHERE brand_id = ? AND UPPER(model_number) = ?
                    UNION
                    SELECT ps.product_id FROM dbo.product_skus AS ps WITH (UPDLOCK, HOLDLOCK)
                    INNER JOIN dbo.products AS p ON p.product_id = ps.product_id
                    WHERE p.brand_id = ? AND UPPER(ps.model_number) = ?
                    """,
                    brand_id,
                    identifier,
                    brand_id,
                    identifier,
                ).fetchall()
            matches.update(int(row[0]) for row in rows)
        if len(matches) > 1:
            raise MappingConflictError("Identifiers resolve to multiple canonical products")
        return next(iter(matches)) if matches else None

    def _insert_product(
        self, cursor: pyodbc.Cursor, product: NormalizedProduct, brand_id: int, category_id: int
    ) -> int:
        row = cursor.execute(
            """
            SET NOCOUNT ON;
            INSERT INTO dbo.products
                (brand_id, category_id, product_name, model_number, description, product_url,
                 image_url, lifecycle_status)
            VALUES (?, ?, ?, ?, ?, ?, ?, 'unknown');
            SELECT CAST(SCOPE_IDENTITY() AS BIGINT);
            """,
            brand_id,
            category_id,
            product.canonical_product_name,
            _core_model_number(product.normalized_model_number),
            product.description,
            product.canonical_url,
            str(product.image_url) if product.image_url else None,
        ).fetchone()
        return int(row[0])

    def _enrich_product(self, cursor: pyodbc.Cursor, product_id: int, product: NormalizedProduct) -> None:
        cursor.execute(
            """
            UPDATE dbo.products
            SET model_number = COALESCE(model_number, ?), description = COALESCE(description, ?),
                product_url = COALESCE(product_url, ?), image_url = COALESCE(image_url, ?),
                updated_at = CASE WHEN model_number IS NULL OR description IS NULL OR
                    product_url IS NULL OR image_url IS NULL THEN SYSUTCDATETIME() ELSE updated_at END
            WHERE product_id = ?
            """,
            _core_model_number(product.normalized_model_number),
            product.description,
            product.canonical_url,
            str(product.image_url) if product.image_url else None,
            product_id,
        )

    def _upsert_sku(self, cursor: pyodbc.Cursor, product_id: int, product: NormalizedProduct) -> int | None:
        identifiers = (product.normalized_model_number, product.normalized_manufacturer_sku, product.gtin)
        if not any(identifiers):
            return None
        rows = cursor.execute(
            """
            SELECT product_sku_id FROM dbo.product_skus WITH (UPDLOCK, HOLDLOCK)
            WHERE product_id = ? AND
                ((? IS NOT NULL AND model_number = ?) OR
                 (? IS NOT NULL AND manufacturer_sku = ?) OR
                 (? IS NOT NULL AND gtin = ?))
            """,
            product_id,
            product.normalized_model_number,
            product.normalized_model_number,
            product.normalized_manufacturer_sku,
            product.normalized_manufacturer_sku,
            product.gtin,
            product.gtin,
        ).fetchall()
        ids = {int(row[0]) for row in rows}
        if len(ids) > 1:
            raise MappingConflictError("Collected SKU identifiers resolve to multiple SKUs on one product")
        if ids:
            sku_id = next(iter(ids))
            cursor.execute(
                """
                UPDATE dbo.product_skus
                SET model_number = COALESCE(model_number, ?),
                    manufacturer_sku = COALESCE(manufacturer_sku, ?), gtin = COALESCE(gtin, ?),
                    updated_at = SYSUTCDATETIME()
                WHERE product_sku_id = ?
                """,
                product.normalized_model_number,
                product.normalized_manufacturer_sku,
                product.gtin,
                sku_id,
            )
            return sku_id
        row = cursor.execute(
            """
            SET NOCOUNT ON;
            INSERT INTO dbo.product_skus
                (product_id, model_number, manufacturer_sku, gtin, lifecycle_status, is_currently_sold)
            VALUES (?, ?, ?, ?, 'unknown', ?);
            SELECT CAST(SCOPE_IDENTITY() AS BIGINT);
            """,
            product_id,
            product.normalized_model_number,
            product.normalized_manufacturer_sku,
            product.gtin,
            0 if product.availability_status.value == "discontinued" else None,
        ).fetchone()
        return int(row[0])

    def _upsert_listing(
        self,
        cursor: pyodbc.Cursor,
        product_id: int,
        source_id: int,
        product: NormalizedProduct,
        existing: tuple[int, int, int] | None,
    ) -> int:
        observed_at = _as_utc_naive(product.collected_at)
        if existing:
            listing_id = existing[0]
            cursor.execute(
                """
                UPDATE dbo.product_listings
                SET source_product_id = COALESCE(source_product_id, ?), listing_url = ?, listing_title = ?,
                    availability_status = ?,
                    last_seen_at = CASE WHEN ? > last_seen_at THEN ? ELSE last_seen_at END,
                    updated_at = SYSUTCDATETIME()
                WHERE listing_id = ?
                """,
                product.source_product_id,
                product.canonical_url,
                product.title,
                product.availability_status.value,
                observed_at,
                observed_at,
                listing_id,
            )
            return listing_id
        row = cursor.execute(
            """
            SET NOCOUNT ON;
            INSERT INTO dbo.product_listings
                (product_id, source_id, source_product_id, listing_url, listing_title,
                 availability_status, first_seen_at, last_seen_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?);
            SELECT CAST(SCOPE_IDENTITY() AS BIGINT);
            """,
            product_id,
            source_id,
            product.source_product_id,
            product.canonical_url,
            product.title,
            product.availability_status.value,
            observed_at,
            observed_at,
        ).fetchone()
        return int(row[0])

    def _upsert_listing_sku(
        self, cursor: pyodbc.Cursor, listing_id: int, sku_id: int, product_id: int, source_id: int, run_id: int
    ) -> None:
        cursor.execute(
            """
            IF NOT EXISTS (
                SELECT 1 FROM dbo.product_listing_skus WITH (UPDLOCK, HOLDLOCK)
                WHERE listing_id = ? AND product_sku_id = ?
            )
            INSERT INTO dbo.product_listing_skus
                (listing_id, product_sku_id, product_id, source_id, is_primary, mapping_status,
                 confidence_score, collection_run_id, mapping_notes, mapped_by)
            VALUES (?, ?, ?, ?, 1, 'confirmed', 1.0000, ?,
                    'Exact retailer-published manufacturer identifier', 'lowes_first_alert');
            """,
            listing_id,
            sku_id,
            listing_id,
            sku_id,
            product_id,
            source_id,
            run_id,
        )

    def _append_price_if_changed(
        self, cursor: pyodbc.Cursor, listing_id: int, product: NormalizedProduct, run_id: int
    ) -> None:
        if product.price is None:
            return
        observed_at = _as_utc_naive(product.collected_at)
        duplicate = cursor.execute(
            """
            SELECT TOP (1) 1 FROM dbo.price_observations WITH (UPDLOCK, HOLDLOCK)
            WHERE listing_id = ? AND observed_at = ? AND price = ? AND currency_code = ?
              AND ((original_price = ?) OR (original_price IS NULL AND ? IS NULL))
            """,
            listing_id,
            observed_at,
            product.price,
            product.currency_code,
            product.original_price,
            product.original_price,
        ).fetchone()
        if duplicate:
            return
        row = cursor.execute(
            """
            SELECT TOP (1) price, original_price, currency_code
            FROM dbo.price_observations WITH (UPDLOCK, HOLDLOCK)
            WHERE listing_id = ? ORDER BY observed_at DESC, price_observation_id DESC
            """,
            listing_id,
        ).fetchone()
        latest = (Decimal(row[0]), Decimal(row[1]) if row[1] is not None else None, str(row[2])) if row else None
        if price_observation_changed(latest, product.price, product.original_price, product.currency_code):
            cursor.execute(
                """
                INSERT INTO dbo.price_observations
                    (listing_id, price, original_price, currency_code, observed_at, collection_run_id)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                listing_id,
                product.price,
                product.original_price,
                product.currency_code,
                observed_at,
                run_id,
            )

    def _append_rating_if_changed(
        self, cursor: pyodbc.Cursor, listing_id: int, product: NormalizedProduct, run_id: int
    ) -> None:
        if product.rating is None and product.review_count is None:
            return
        observed_at = _as_utc_naive(product.collected_at)
        duplicate = cursor.execute(
            """
            SELECT TOP (1) 1 FROM dbo.rating_review_observations WITH (UPDLOCK, HOLDLOCK)
            WHERE listing_id = ? AND observed_at = ? AND rating_scale = ?
              AND ((rating = ?) OR (rating IS NULL AND ? IS NULL))
              AND ((review_count = ?) OR (review_count IS NULL AND ? IS NULL))
            """,
            listing_id,
            observed_at,
            product.rating_scale,
            product.rating,
            product.rating,
            product.review_count,
            product.review_count,
        ).fetchone()
        if duplicate:
            return
        row = cursor.execute(
            """
            SELECT TOP (1) rating, rating_scale, review_count
            FROM dbo.rating_review_observations WITH (UPDLOCK, HOLDLOCK)
            WHERE listing_id = ? ORDER BY observed_at DESC, rating_review_observation_id DESC
            """,
            listing_id,
        ).fetchone()
        latest = (
            (Decimal(row[0]) if row[0] is not None else None, Decimal(row[1]), int(row[2]) if row[2] is not None else None)
            if row
            else None
        )
        if rating_observation_changed(latest, product.rating, product.rating_scale, product.review_count):
            cursor.execute(
                """
                INSERT INTO dbo.rating_review_observations
                    (listing_id, rating, rating_scale, review_count, observed_at, collection_run_id)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                listing_id,
                product.rating,
                product.rating_scale,
                product.review_count,
                observed_at,
                run_id,
            )

    def _append_specification_if_changed(
        self,
        cursor: pyodbc.Cursor,
        product_id: int,
        category_id: int,
        source_id: int,
        listing_id: int,
        run_id: int,
        product: NormalizedProduct,
        specification: ProductSpecification,
    ) -> None:
        name = normalize_specification_name(specification.name)
        if not name:
            return
        row = cursor.execute(
            """
            SELECT specification_definition_id FROM dbo.specification_definitions WITH (UPDLOCK, HOLDLOCK)
            WHERE category_id = ? AND specification_name = ?
            """,
            category_id,
            name,
        ).fetchone()
        if row:
            definition_id = int(row[0])
        else:
            value_type = "number" if specification.numeric_value is not None else "text"
            row = cursor.execute(
                """
                SET NOCOUNT ON;
                INSERT INTO dbo.specification_definitions
                    (category_id, specification_name, display_name, value_type, default_unit)
                VALUES (?, ?, ?, ?, ?);
                SELECT CAST(SCOPE_IDENTITY() AS INT);
                """,
                category_id,
                name,
                specification.name,
                value_type,
                specification.unit,
            ).fetchone()
            definition_id = int(row[0])
        latest = cursor.execute(
            """
            SELECT TOP (1) spec_value, numeric_value, unit
            FROM dbo.product_specifications WITH (UPDLOCK, HOLDLOCK)
            WHERE product_id = ? AND specification_definition_id = ? AND source_id = ? AND listing_id = ?
            ORDER BY observed_at DESC, product_specification_id DESC
            """,
            product_id,
            definition_id,
            source_id,
            listing_id,
        ).fetchone()
        latest_value = (
            (str(latest[0]), Decimal(latest[1]) if latest[1] is not None else None, latest[2]) if latest else None
        )
        current_value = (specification.value, specification.numeric_value, specification.unit)
        observed_at = _as_utc_naive(product.collected_at)
        duplicate = cursor.execute(
            """
            SELECT TOP (1) 1 FROM dbo.product_specifications WITH (UPDLOCK, HOLDLOCK)
            WHERE product_id = ? AND specification_definition_id = ? AND source_id = ? AND listing_id = ?
              AND observed_at = ? AND spec_value = ?
              AND ((numeric_value = ?) OR (numeric_value IS NULL AND ? IS NULL))
              AND ((unit = ?) OR (unit IS NULL AND ? IS NULL))
            """,
            product_id,
            definition_id,
            source_id,
            listing_id,
            observed_at,
            specification.value,
            specification.numeric_value,
            specification.numeric_value,
            specification.unit,
            specification.unit,
        ).fetchone()
        if latest_value != current_value and not duplicate:
            cursor.execute(
                """
                INSERT INTO dbo.product_specifications
                    (product_id, specification_definition_id, source_id, listing_id, spec_value,
                     numeric_value, unit, source_url, observed_at, collection_run_id)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                product_id,
                definition_id,
                source_id,
                listing_id,
                specification.value,
                specification.numeric_value,
                specification.unit,
                product.canonical_url,
                observed_at,
                run_id,
            )


def _core_model_number(value: str | None) -> str | None:
    """Migration 001 allows 200 chars; migration 003 SKU models allow 300."""
    return value if value is not None and len(value) <= 200 else None


def _as_utc_naive(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value
    return value.astimezone(timezone.utc).replace(tzinfo=None)
