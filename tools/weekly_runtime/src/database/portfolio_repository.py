from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import timezone
from typing import Any

from src.database.repository import HubRepository
from src.models.portfolio import (
    CatalogManifestContract,
    ComparisonSetContract,
    EvidenceDatasetContract,
    GovernedReviewBatchContract,
    GovernedReviewItemContract,
)


class PortfolioPayloadConflict(RuntimeError):
    pass


@dataclass(frozen=True)
class PersistedCatalogManifest:
    catalog_manifest_id: int
    action: str
    item_count: int


class PortfolioRepository:
    def __init__(self, hub_repository: HubRepository | None = None) -> None:
        self.hub_repository = hub_repository or HubRepository()

    def persist_catalog_manifest(
        self, cursor: Any, manifest: CatalogManifestContract
    ) -> PersistedCatalogManifest:
        brand_id = self.hub_repository.resolve_brand(cursor, manifest.brand_name)
        source_id = self.hub_repository.resolve_source(cursor, manifest.source_name)
        content_hash = bytes.fromhex(manifest.content_sha256)
        existing = cursor.execute(
            "SELECT catalog_manifest_id, content_sha256 FROM dbo.catalog_manifests WHERE manifest_key = ?",
            manifest.manifest_key,
        ).fetchone()
        if existing is not None:
            if existing[1] is not None and bytes(existing[1]) != content_hash:
                raise PortfolioPayloadConflict("catalog manifest key already has different content")
            return PersistedCatalogManifest(int(existing[0]), "reused", len(manifest.items))
        inserted = cursor.execute(
            """
            SET NOCOUNT ON;
            INSERT INTO dbo.catalog_manifests
                (manifest_key, manifest_name, brand_id, source_id, market_code,
                 manifest_status, effective_at, generated_at, expected_item_count,
                 source_reference, content_sha256, metadata_json)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
            SELECT CAST(SCOPE_IDENTITY() AS BIGINT);
            """,
            manifest.manifest_key,
            manifest.manifest_name,
            brand_id,
            source_id,
            manifest.market_code,
            manifest.manifest_status,
            _utc_naive(manifest.effective_at),
            _utc_naive(manifest.generated_at),
            len(manifest.items),
            manifest.source_reference,
            content_hash,
            json.dumps(manifest.metadata, ensure_ascii=False),
        ).fetchone()
        manifest_id = int(inserted[0])
        for item in manifest.items:
            convenience = {identifier.identifier_type.value: identifier.value for identifier in item.identifiers}
            row = cursor.execute(
                """
                SET NOCOUNT ON;
                INSERT INTO dbo.catalog_manifest_items
                    (catalog_manifest_id, expected_identity_key, expected_product_name,
                     expected_model_number, expected_manufacturer_sku, expected_gtin,
                     lifecycle_status, coverage_status, observed_status,
                     reconciliation_status, exception_reason, metadata_json)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
                SELECT CAST(SCOPE_IDENTITY() AS BIGINT);
                """,
                manifest_id,
                item.identity_key,
                item.product_name,
                convenience.get("manufacturer_model"),
                convenience.get("mpn"),
                convenience.get("gtin") or convenience.get("upc"),
                item.lifecycle_status,
                item.coverage_status.value,
                item.observed_status.value,
                "excepted" if item.coverage_status.value == "excepted" else "unresolved",
                item.exception_reason,
                json.dumps(item.metadata, ensure_ascii=False),
            ).fetchone()
            item_id = int(row[0])
            for identifier in item.identifiers:
                identifier_source_id = (
                    self.hub_repository.resolve_source(cursor, identifier.source_name)
                    if identifier.source_name else None
                )
                cursor.execute(
                    """
                    INSERT INTO dbo.catalog_manifest_item_identifiers
                        (catalog_manifest_item_id, identifier_type, identifier_value,
                         normalized_value, source_id, market_code, is_primary)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    item_id,
                    identifier.identifier_type.value,
                    identifier.value,
                    identifier.normalized_value,
                    identifier_source_id,
                    identifier.market_code,
                    identifier.is_primary,
                )
        return PersistedCatalogManifest(manifest_id, "inserted", len(manifest.items))

    def resolve_or_create_dataset(
        self, cursor: Any, dataset: EvidenceDatasetContract
    ) -> int:
        existing = cursor.execute(
            "SELECT evidence_dataset_id FROM dbo.evidence_datasets WHERE dataset_key = ?",
            dataset.dataset_key,
        ).fetchone()
        if existing is not None:
            return int(existing[0])
        row = cursor.execute(
            """
            SET NOCOUNT ON;
            INSERT INTO dbo.evidence_datasets
                (dataset_key, dataset_name, dataset_type, dataset_status, description,
                 measurement_period_start, measurement_period_end, provenance_json)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?);
            SELECT CAST(SCOPE_IDENTITY() AS BIGINT);
            """,
            dataset.dataset_key,
            dataset.dataset_name,
            dataset.dataset_type,
            dataset.dataset_status,
            dataset.description,
            dataset.measurement_period_start,
            dataset.measurement_period_end,
            json.dumps(dataset.provenance, ensure_ascii=False),
        ).fetchone()
        return int(row[0])

    def start_review_batch(
        self,
        cursor: Any,
        batch: GovernedReviewBatchContract,
        *,
        source_id: int,
        collection_run_id: int,
    ) -> tuple[int, int | None]:
        dataset_id = self.resolve_or_create_dataset(cursor, batch.dataset) if batch.dataset else None
        content_hash = bytes.fromhex(batch.content_sha256)
        existing = cursor.execute(
            "SELECT review_batch_id, content_sha256, evidence_dataset_id FROM dbo.review_batches WHERE batch_key = ?",
            batch.batch_key,
        ).fetchone()
        if existing is not None:
            if existing[1] is not None and bytes(existing[1]) != content_hash:
                raise PortfolioPayloadConflict("review batch key already has different content")
            return int(existing[0]), int(existing[2]) if existing[2] is not None else dataset_id
        brands = {item.brand_name for item in batch.reviews}
        brand_id = self.hub_repository.resolve_brand(cursor, next(iter(brands))) if len(brands) == 1 else None
        row = cursor.execute(
            """
            SET NOCOUNT ON;
            INSERT INTO dbo.review_batches
                (batch_key, batch_name, source_id, brand_id, evidence_dataset_id,
                 collection_run_id, market_code, collection_method, schema_version,
                 batch_status, record_count, content_sha256, provenance_url,
                 collected_at, metadata_json)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'validated', ?, ?, ?, ?, ?);
            SELECT CAST(SCOPE_IDENTITY() AS BIGINT);
            """,
            batch.batch_key,
            batch.batch_name,
            source_id,
            brand_id,
            dataset_id,
            collection_run_id,
            batch.market_code,
            batch.collection_method,
            batch.schema_version,
            len(batch.reviews),
            content_hash,
            batch.provenance_url,
            _utc_naive(batch.collected_at),
            json.dumps(batch.metadata, ensure_ascii=False),
        ).fetchone()
        return int(row[0]), dataset_id

    def link_batch_review(
        self,
        cursor: Any,
        *,
        review_batch_id: int,
        dataset_id: int | None,
        review_id: int,
        item: GovernedReviewItemContract,
        input_ordinal: int,
        effective_mapping_status: str,
        effective_mapping_confidence: Any = None,
    ) -> None:
        raw_hash = hashlib.sha256(
            json.dumps(item.model_dump(mode="json"), sort_keys=True, separators=(",", ":")).encode("utf-8")
        ).digest()
        cursor.execute(
            """
            IF NOT EXISTS
            (
                SELECT 1 FROM dbo.review_batch_reviews
                WHERE review_batch_id = ? AND review_id = ?
            )
            INSERT INTO dbo.review_batch_reviews
                (review_batch_id, review_id, batch_review_key, input_ordinal,
                 raw_record_sha256, raw_evidence_reference, mapping_status,
                 mapping_confidence)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            review_batch_id,
            review_id,
            review_batch_id,
            review_id,
            item.review_key,
            input_ordinal,
            raw_hash,
            item.raw_evidence_reference,
            effective_mapping_status,
            effective_mapping_confidence,
        )
        if dataset_id is not None:
            cursor.execute(
                """
                IF NOT EXISTS
                (
                    SELECT 1 FROM dbo.evidence_dataset_memberships
                    WHERE evidence_dataset_id = ? AND dataset_item_key = ?
                )
                INSERT INTO dbo.evidence_dataset_memberships
                    (evidence_dataset_id, dataset_item_key, review_id, inclusion_status)
                VALUES (?, ?, ?, 'included')
                """,
                dataset_id,
                item.review_key,
                dataset_id,
                item.review_key,
                review_id,
            )

    def complete_review_batch(self, cursor: Any, review_batch_id: int, status: str) -> None:
        cursor.execute(
            """
            UPDATE dbo.review_batches
            SET batch_status = ?, updated_at = SYSUTCDATETIME()
            WHERE review_batch_id = ?
            """,
            status,
            review_batch_id,
        )

    def persist_comparison_set(self, cursor: Any, comparison: ComparisonSetContract) -> tuple[int, str]:
        existing = cursor.execute(
            "SELECT comparison_set_id FROM dbo.comparison_sets WHERE comparison_set_key = ?",
            comparison.comparison_set_key,
        ).fetchone()
        if existing is not None:
            return int(existing[0]), "reused"
        row = cursor.execute(
            """
            SET NOCOUNT ON;
            INSERT INTO dbo.comparison_sets
                (comparison_set_key, comparison_set_name, comparison_purpose,
                 market_code, governance_status, description)
            VALUES (?, ?, ?, ?, ?, ?);
            SELECT CAST(SCOPE_IDENTITY() AS BIGINT);
            """,
            comparison.comparison_set_key,
            comparison.comparison_set_name,
            comparison.comparison_purpose,
            comparison.market_code,
            comparison.governance_status,
            comparison.description,
        ).fetchone()
        comparison_set_id = int(row[0])
        for member in comparison.members:
            cursor.execute(
                """
                INSERT INTO dbo.comparison_set_members
                    (comparison_set_id, product_sku_id, member_role, display_order,
                     competitive_product_mapping_id, rationale, governance_status)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                comparison_set_id,
                member.product_sku_id,
                member.member_role,
                member.display_order,
                member.competitive_product_mapping_id,
                member.rationale,
                member.governance_status,
            )
        return comparison_set_id, "inserted"


def _utc_naive(value):
    if value is None or value.tzinfo is None:
        return value
    return value.astimezone(timezone.utc).replace(tzinfo=None)
