from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from decimal import Decimal
import re
from typing import Any

from src.intelligence.persistence import AnalysisIdentityMap, THEME_TO_GOVERNED_TERM
from src.processing.normalization import normalize_identifier
from src.processing.review_evidence_loader import CATEGORY_ALIASES, SOURCE_ALIASES


@dataclass(frozen=True)
class IdentityResolutionResult:
    identities: AnalysisIdentityMap | None
    reviews_resolved: int
    skus_resolved: int
    brands_resolved: int
    categories_resolved: int
    taxonomy_terms_resolved: int
    missing: tuple[str, ...]
    conflicts: tuple[str, ...]

    @property
    def valid(self) -> bool:
        return not self.missing and not self.conflicts and self.identities is not None

    def summary(self) -> dict[str, Any]:
        return {
            "identities_resolved": {
                "reviews": self.reviews_resolved,
                "product_skus": self.skus_resolved,
                "brands": self.brands_resolved,
                "categories": self.categories_resolved,
                "taxonomy_terms": self.taxonomy_terms_resolved,
            },
            "identities_missing": list(self.missing),
            "identity_conflicts": list(self.conflicts),
            "identity_resolution_valid": self.valid,
        }


class BackendV1IdentityResolver:
    """Resolve only identities already persisted for one governed evidence population."""

    def resolve(
        self,
        cursor: Any,
        output: dict[str, Any],
        *,
        dataset_origin: str,
    ) -> IdentityResolutionResult:
        expected_reviews = {row["review_id"]: row for row in output["sentiment_results"]}
        rows = cursor.execute(
            """
            SELECT
                JSON_VALUE(r.raw_metadata_json, '$.dataset_review_id') AS dataset_review_id,
                r.review_id,
                ds.source_name,
                r.star_rating,
                r.rating_evidence_type,
                rsm.product_sku_id,
                rsm.mapping_status,
                p.brand_id,
                b.brand_name,
                p.category_id,
                pc.category_name,
                ps.product_id AS sku_product_id,
                pl.product_id AS listing_product_id,
                ps.model_number,
                ps.manufacturer_sku,
                ps.gtin,
                ps.internal_sku
            FROM dbo.reviews AS r
            INNER JOIN dbo.data_sources AS ds ON ds.source_id = r.source_id
            LEFT JOIN dbo.review_sku_mappings AS rsm
                ON rsm.review_id = r.review_id AND rsm.mapping_status = 'exact'
            LEFT JOIN dbo.product_skus AS ps ON ps.product_sku_id = rsm.product_sku_id
            LEFT JOIN dbo.products AS p ON p.product_id = ps.product_id
            LEFT JOIN dbo.brands AS b ON b.brand_id = p.brand_id
            LEFT JOIN dbo.product_categories AS pc ON pc.category_id = p.category_id
            LEFT JOIN dbo.product_listings AS pl ON pl.listing_id = r.listing_id
            WHERE JSON_VALUE(r.raw_metadata_json, '$.evidence_origin') = ?
            ORDER BY dataset_review_id, r.review_id
            """,
            dataset_origin,
        ).fetchall()
        by_dataset_id: dict[str, list[Any]] = defaultdict(list)
        conflicts: list[str] = []
        for row in rows:
            local_id = str(row[0] or "")
            if not local_id:
                conflicts.append(f"database review {row[1]} has no dataset_review_id")
                continue
            by_dataset_id[local_id].append(row)

        review_ids: dict[str, int] = {}
        sku_by_logical_key: dict[str, set[int]] = defaultdict(set)
        missing: list[str] = []
        for local_id, expected in expected_reviews.items():
            matches = by_dataset_id.get(local_id, [])
            if not matches:
                missing.append(f"review:{local_id}")
                continue
            if len(matches) != 1:
                conflicts.append(
                    f"dataset review {local_id} resolves to {len(matches)} database rows/exact mappings"
                )
                continue
            row = matches[0]
            review_id = int(row[1])
            expected_source = SOURCE_ALIASES.get(str(expected["source"]).casefold())
            if row[2] != expected_source:
                conflicts.append(
                    f"review {local_id} source conflict: expected {expected_source!r}, found {row[2]!r}"
                )
            expected_rating = (
                Decimal(str(expected["rating_used"]))
                if expected.get("rating_used") is not None
                else None
            )
            actual_rating = Decimal(row[3]) if row[3] is not None else None
            if actual_rating != expected_rating or str(row[4]) != expected["rating_evidence_type"]:
                conflicts.append(f"review {local_id} rating evidence conflicts with the governed export")
            if row[5] is None or row[6] != "exact":
                missing.append(f"exact_review_sku_mapping:{local_id}")
                continue
            if row[8] != expected["brand"]:
                conflicts.append(
                    f"review {local_id} brand conflict: expected {expected['brand']!r}, found {row[8]!r}"
                )
            expected_category = CATEGORY_ALIASES.get(expected["category"])
            if row[10] != expected_category:
                conflicts.append(
                    f"review {local_id} category conflict: expected {expected_category!r}, found {row[10]!r}"
                )
            if row[11] is None or row[12] is None or int(row[11]) != int(row[12]):
                conflicts.append(f"review {local_id} listing product and exact SKU product conflict")
            requested = _identity_tokens(str(expected["model_sku"]))
            actual = {
                token
                for token in (normalize_identifier(value) for value in row[13:17])
                if token
            }
            if not requested.intersection(actual):
                conflicts.append(
                    f"review {local_id} exact SKU identifiers do not match {expected['model_sku']!r}"
                )
            review_ids[local_id] = review_id
            logical_key = f"{expected['brand']}|{expected['model_sku']}"
            sku_by_logical_key[logical_key].add(int(row[5]))

        unexpected = sorted(set(by_dataset_id) - set(expected_reviews))
        conflicts.extend(f"unexpected dataset review:{local_id}" for local_id in unexpected)
        product_sku_ids: dict[str, int] = {}
        for logical_key in sorted({
            row["scope_reference"]
            for row in output["calculated_metrics"]
            if row["scope_type"] == "product_sku"
        }):
            ids = sku_by_logical_key.get(logical_key, set())
            if not ids:
                missing.append(f"product_sku:{logical_key}")
            elif len(ids) != 1:
                conflicts.append(f"logical SKU {logical_key!r} resolves to {sorted(ids)}")
            else:
                product_sku_ids[logical_key] = next(iter(ids))

        brand_ids = self._resolve_named_ids(
            cursor,
            table="dbo.brands",
            id_column="brand_id",
            name_column="brand_name",
            names={
                row["scope_reference"]
                for row in output["calculated_metrics"]
                if row["scope_type"] == "brand"
            },
            active_predicate="is_active = 1",
            entity="brand",
            missing=missing,
            conflicts=conflicts,
        )
        category_names = {
            row["scope_reference"]
            for row in output["calculated_metrics"]
            if row["scope_type"] == "category"
        }
        category_lookup = {name: CATEGORY_ALIASES.get(name, name) for name in category_names}
        resolved_categories = self._resolve_named_ids(
            cursor,
            table="dbo.product_categories",
            id_column="category_id",
            name_column="category_name",
            names=set(category_lookup.values()),
            active_predicate="is_active = 1",
            entity="category",
            missing=missing,
            conflicts=conflicts,
        )
        category_ids = {
            logical: resolved_categories[database_name]
            for logical, database_name in category_lookup.items()
            if database_name in resolved_categories
        }
        term_codes = set(THEME_TO_GOVERNED_TERM.values())
        taxonomy_term_ids = self._resolve_named_ids(
            cursor,
            table="dbo.review_taxonomy_terms",
            id_column="taxonomy_term_id",
            name_column="term_code",
            names=term_codes,
            active_predicate="is_active = 1 AND governance_status = 'approved'",
            entity="taxonomy_term",
            missing=missing,
            conflicts=conflicts,
        )
        identities = None
        if not missing and not conflicts:
            identities = AnalysisIdentityMap(
                review_ids=review_ids,
                brand_ids=brand_ids,
                category_ids=category_ids,
                product_sku_ids=product_sku_ids,
                taxonomy_term_ids=taxonomy_term_ids,
            )
        return IdentityResolutionResult(
            identities=identities,
            reviews_resolved=len(review_ids),
            skus_resolved=len(product_sku_ids),
            brands_resolved=len(brand_ids),
            categories_resolved=len(category_ids),
            taxonomy_terms_resolved=len(taxonomy_term_ids),
            missing=tuple(sorted(set(missing))),
            conflicts=tuple(sorted(set(conflicts))),
        )

    def _resolve_named_ids(
        self,
        cursor: Any,
        *,
        table: str,
        id_column: str,
        name_column: str,
        names: set[str],
        active_predicate: str,
        entity: str,
        missing: list[str],
        conflicts: list[str],
    ) -> dict[str, int]:
        if not names:
            return {}
        placeholders = ", ".join("?" for _ in names)
        rows = cursor.execute(
            f"SELECT {id_column}, {name_column} FROM {table} WHERE {name_column} IN ({placeholders}) AND {active_predicate}",
            *sorted(names),
        ).fetchall()
        grouped: dict[str, list[int]] = defaultdict(list)
        for row in rows:
            grouped[str(row[1])].append(int(row[0]))
        resolved: dict[str, int] = {}
        for name in sorted(names):
            ids = grouped.get(name, [])
            if not ids:
                missing.append(f"{entity}:{name}")
            elif len(ids) != 1:
                conflicts.append(f"{entity} {name!r} resolves to {ids}")
            else:
                resolved[name] = ids[0]
        return resolved


def _identity_tokens(model_sku: str) -> set[str]:
    tokens = {
        token
        for token in (
            normalize_identifier(value) for value in model_sku.split("/")
        )
        if token
    }
    if len(tokens) == 1:
        only = next(iter(tokens))
        bundled = re.fullmatch(r"(\d{6,})-([A-Z]+\d+)-(\d+)", only)
        if bundled:
            tokens.update(bundled.group(1, 2))
    return tokens
