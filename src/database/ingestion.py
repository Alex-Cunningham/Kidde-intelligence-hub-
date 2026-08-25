from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass

import pyodbc

from config.settings import Settings
from src.collectors.base import CollectionRunSource, ProductCollector
from src.database.connection import AzureSqlConnectionFactory
from src.database.repository import (
    HubRepository,
    ManualReviewQueueResult,
    MappingConflictError,
)
from src.models.products import NormalizedProduct
from src.processing.failure_reporting import (
    RecordFailure,
    build_record_failure,
    sanitize_error_message,
)
from src.processing.normalization import normalize_product

LOGGER = logging.getLogger(__name__)


@dataclass(frozen=True)
class IngestionSummary:
    collection_run_id: int
    records_processed: int
    records_succeeded: int
    records_failed: int
    status: str
    manual_review_created: int = 0
    manual_review_reused: int = 0
    failures: tuple[RecordFailure, ...] = ()


@dataclass(frozen=True)
class IngestionRecordResult:
    product: NormalizedProduct
    status: str
    collection_run_id: int
    error: str | None = None
    manual_review_action: str | None = None
    queue_id: int | None = None
    failure: RecordFailure | None = None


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
        on_record_result: Callable[[IngestionRecordResult], None] | None = None,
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
                on_record_result,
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
                products = [
                    normalize_product(item)
                    for item in collector.collect(max_products=max_products)
                ]
                if not products:
                    raise RuntimeError(
                        f"Collection produced no valid {collector.brand_name} products"
                    )
            except Exception as exc:
                connection.rollback()
                self.repository.complete_run(
                    cursor,
                    run_id,
                    "failed",
                    0,
                    0,
                    0,
                    sanitize_error_message(str(exc), max_length=8000),
                )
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
        on_record_result: Callable[[IngestionRecordResult], None] | None = None,
    ) -> IngestionSummary:
        processed = failed = rejected_records
        succeeded = 0
        manual_review_created = manual_review_reused = 0
        errors: list[str] = list(rejection_errors or [])
        failures: list[RecordFailure] = []

        for product in products:
            processed += 1
            record_status = "failed"
            record_error: str | None = None
            manual_review_action: str | None = None
            queue_id: int | None = None
            failure: RecordFailure | None = None
            try:
                if _is_test_fixture(product):
                    failed += 1
                    record_error = "test-only fixture blocked"
                    errors.append(
                        f"{product.source_product_id or product.canonical_url}: {record_error}"
                    )
                    failure = _product_failure(
                        product, "validation", record_error, "TestFixtureBlocked", retryable=False
                    )
                else:
                    family_review_only = _is_family_mapping_only_review(product)
                    if product.requires_manual_review and not family_review_only:
                        review_result = self.repository.queue_manual_review(
                            cursor, product, product.review_reason or "Uncertain product mapping"
                        )
                        manual_review_action, queue_id = _review_outcome(review_result)
                        connection.commit()
                        failed += 1
                        record_error = product.review_reason or "Uncertain product mapping"
                        failure = _product_failure(
                            product,
                            "manual-review/blocking validation",
                            record_error,
                            "ManualReviewRequired",
                            manual_review_action=manual_review_action,
                            queue_id=queue_id,
                            retryable=False,
                        )
                    else:
                        listing_id = self.repository.ingest_product(
                            cursor, product, brand_id, source_id, run_id
                        )
                        if family_review_only:
                            review_result = self.repository.queue_manual_review(
                                cursor,
                                product,
                                product.family_mapping_review_reason
                                or "Unresolved product-family mapping",
                                listing_id=listing_id,
                            )
                            manual_review_action, queue_id = _review_outcome(review_result)
                        connection.commit()
                        succeeded += 1
                        record_status = "succeeded"
                if manual_review_action == "created":
                    manual_review_created += 1
                elif manual_review_action == "reused":
                    manual_review_reused += 1
            except MappingConflictError as exc:
                connection.rollback()
                review_result = self.repository.queue_manual_review(cursor, product, str(exc))
                manual_review_action, queue_id = _review_outcome(review_result)
                connection.commit()
                failed += 1
                record_error = sanitize_error_message(str(exc))
                failure = _product_failure(
                    product,
                    "identity resolution",
                    record_error,
                    type(exc).__name__,
                    manual_review_action=manual_review_action,
                    queue_id=queue_id,
                    retryable=False,
                )
                errors.append(
                    f"{product.source_product_id or product.canonical_url}: {record_error}"
                )
                if manual_review_action == "created":
                    manual_review_created += 1
                elif manual_review_action == "reused":
                    manual_review_reused += 1
            except Exception as exc:
                connection.rollback()
                failed += 1
                record_error = sanitize_error_message(str(exc))
                failure = _product_failure(
                    product, "database ingestion", exc, type(exc).__name__
                )
                errors.append(
                    f"{product.source_product_id or product.canonical_url}: {record_error}"
                )
                LOGGER.error(
                    "Failed to ingest %s product %s: %s",
                    product.source_name,
                    product.canonical_url,
                    record_error,
                )
            if failure is not None:
                failures.append(failure)
            if on_record_result:
                on_record_result(
                    IngestionRecordResult(
                        product=product,
                        status=record_status,
                        collection_run_id=run_id,
                        error=record_error,
                        manual_review_action=manual_review_action,
                        queue_id=queue_id,
                        failure=failure,
                    )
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
        return IngestionSummary(
            run_id,
            processed,
            succeeded,
            failed,
            status,
            manual_review_created,
            manual_review_reused,
            tuple(failures),
        )


def _product_failure(
    product: NormalizedProduct,
    stage: str,
    error: BaseException | str,
    error_type: str,
    *,
    manual_review_action: str | None = None,
    queue_id: int | None = None,
    retryable: bool | None = None,
) -> RecordFailure:
    return build_record_failure(
        url=product.canonical_url,
        model_number=product.normalized_model_number,
        manufacturer_sku=product.normalized_manufacturer_sku,
        product_title=product.title,
        stage=stage,
        error=error,
        error_type=error_type,
        manual_review_action=manual_review_action,
        queue_id=queue_id,
        retryable=retryable,
    )


def _review_outcome(value: object) -> tuple[str | None, int | None]:
    if isinstance(value, ManualReviewQueueResult):
        return value.action, value.queue_id
    if isinstance(value, str):
        return value, None
    return None, None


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
