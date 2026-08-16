from __future__ import annotations

import logging
from dataclasses import dataclass

import pyodbc

from config.settings import Settings
from src.collectors.base import CollectionRunSource, ProductCollector
from src.database.connection import AzureSqlConnectionFactory
from src.database.repository import HubRepository, MappingConflictError
from src.models.products import NormalizedProduct
from src.processing.normalization import normalize_product

LOGGER = logging.getLogger(__name__)


@dataclass(frozen=True)
class IngestionSummary:
    collection_run_id: int
    records_processed: int
    records_succeeded: int
    records_failed: int
    status: str


class ProductIngestionService:
    def __init__(self, settings: Settings, repository: HubRepository | None = None) -> None:
        if not settings.allow_azure_sql_writes:
            raise PermissionError(
                "Azure SQL writes are disabled. Set ALLOW_AZURE_SQL_WRITES=true only after reviewing the dry run."
            )
        self.connection_factory = AzureSqlConnectionFactory(settings)
        self.repository = repository or HubRepository()

    def ingest(
        self,
        collector: CollectionRunSource,
        products: list[NormalizedProduct],
        rejected_records: int = 0,
        rejection_errors: list[str] | None = None,
    ) -> IngestionSummary:
        with self.connection_factory.connect() as connection:
            cursor = connection.cursor()
            source_id = self.repository.resolve_source(cursor, collector.source_name)
            brand_id = self.repository.resolve_brand(cursor, collector.brand_name)
            run_id = self.repository.start_run(
                cursor, source_id, collector.collector_name, collector.collector_version
            )
            connection.commit()
            return self._ingest_started_run(
                connection,
                cursor,
                products,
                brand_id,
                source_id,
                run_id,
                rejected_records,
                rejection_errors,
            )

    def collect_and_ingest(
        self, collector: ProductCollector, max_products: int | None = None
    ) -> IngestionSummary:
        """Track source collection failures as part of an approved live run."""
        with self.connection_factory.connect() as connection:
            cursor = connection.cursor()
            source_id = self.repository.resolve_source(cursor, collector.source_name)
            brand_id = self.repository.resolve_brand(cursor, collector.brand_name)
            run_id = self.repository.start_run(
                cursor, source_id, collector.collector_name, collector.collector_version
            )
            connection.commit()
            try:
                products = [normalize_product(item) for item in collector.collect(max_products=max_products)]
                if not products:
                    raise RuntimeError(
                        f"Collection produced no valid {collector.brand_name} products"
                    )
            except Exception as exc:
                connection.rollback()
                self.repository.complete_run(cursor, run_id, "failed", 0, 0, 0, str(exc)[:8000])
                connection.commit()
                raise
            return self._ingest_started_run(
                connection, cursor, products, brand_id, source_id, run_id
            )

    def _ingest_started_run(
        self,
        connection: pyodbc.Connection,
        cursor: pyodbc.Cursor,
        products: list[NormalizedProduct],
        brand_id: int,
        source_id: int,
        run_id: int,
        rejected_records: int = 0,
        rejection_errors: list[str] | None = None,
    ) -> IngestionSummary:
        processed = failed = rejected_records
        succeeded = 0
        errors: list[str] = list(rejection_errors or [])

        for product in products:
            processed += 1
            try:
                if _is_test_fixture(product):
                    failed += 1
                    errors.append(
                        f"{product.source_product_id or product.canonical_url}: test-only fixture blocked"
                    )
                    continue
                family_review_only = _is_family_mapping_only_review(product)
                if product.requires_manual_review and not family_review_only:
                    self.repository.queue_manual_review(
                        cursor, product, product.review_reason or "Uncertain product mapping"
                    )
                    connection.commit()
                    failed += 1
                    continue
                listing_id = self.repository.ingest_product(
                    cursor, product, brand_id, source_id, run_id
                )
                if family_review_only:
                    self.repository.queue_manual_review(
                        cursor,
                        product,
                        product.family_mapping_review_reason
                        or "Unresolved product-family mapping",
                        listing_id=listing_id,
                    )
                connection.commit()
                succeeded += 1
            except MappingConflictError as exc:
                connection.rollback()
                self.repository.queue_manual_review(cursor, product, str(exc))
                connection.commit()
                failed += 1
                errors.append(f"{product.source_product_id or product.canonical_url}: {exc}")
            except Exception as exc:
                connection.rollback()
                failed += 1
                errors.append(f"{product.source_product_id or product.canonical_url}: {exc}")
                LOGGER.exception(
                    "Failed to ingest %s product %s", product.source_name, product.canonical_url
                )

        status = "succeeded" if failed == 0 else "partial" if succeeded else "failed"
        self.repository.complete_run(
            cursor,
            run_id,
            status,
            processed,
            succeeded,
            failed,
            "\n".join(errors)[:8000] or None,
        )
        connection.commit()
        return IngestionSummary(run_id, processed, succeeded, failed, status)


def _is_test_fixture(product: NormalizedProduct) -> bool:
    metadata = product.raw_metadata.get("fixture_metadata", {})
    return isinstance(metadata, dict) and metadata.get("test_only") is True


def _is_family_mapping_only_review(product: NormalizedProduct) -> bool:
    """Allow valid product facts through when only family assignment needs review."""
    reason = product.family_mapping_review_reason
    return bool(
        product.requires_manual_review
        and reason
        and product.product_family_name is None
        and product.review_reason == reason
    )
