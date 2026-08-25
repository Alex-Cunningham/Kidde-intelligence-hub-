from __future__ import annotations

import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from scripts.ingest_kidde_catalog import main
from src.database.ingestion import IngestionRecordResult, IngestionSummary
from src.database.repository import ManualReviewQueueResult
from src.models.products import CollectedProduct
from src.processing.failure_reporting import build_record_failure
from src.processing.kidde_catalog_batch import (
    CatalogCheckpoint,
    build_preflight_report,
    load_kidde_manifest,
    select_manifest_batch,
)
from src.processing.normalization import normalize_product


def _url(index: int) -> str:
    return f"https://www.kidde.com/products/smoke-alarms/test-product-{index}"


def _write_manifest(path: Path, count: int = 6) -> None:
    path.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "generated_at": "2026-08-18T01:00:00Z",
                "products": [
                    {
                        "url": _url(index),
                        "observation_status": "observed",
                        "parse_status": "success",
                        "model_number": f"MODEL-{index}",
                        "manufacturer_sku": f"SKU-{index}",
                        "product_title": f"Manifest Product {index}",
                        "manual_review": index % 2 == 1,
                    }
                    for index in range(count)
                ],
            }
        ),
        encoding="utf-8",
    )


def _product(index: int) -> CollectedProduct:
    return CollectedProduct(
        source_name="Kidde.com",
        brand_name="Kidde",
        title=f"Test Smoke Alarm {index}",
        url=_url(index),
        source_product_id=f"MODEL-{index}",
        model_number=f"MODEL-{index}",
        manufacturer_sku=f"SKU-{index}",
        category_text="Smoke Alarm",
    )


def _json_documents(rendered: str) -> list[dict]:
    decoder = json.JSONDecoder()
    documents: list[dict] = []
    offset = 0
    while offset < len(rendered):
        while offset < len(rendered) and rendered[offset].isspace():
            offset += 1
        if offset >= len(rendered):
            break
        document, offset = decoder.raw_decode(rendered, offset)
        documents.append(document)
    return documents


class KiddeCatalogBatchTests(unittest.TestCase):
    def test_batch_selection_start_offset_and_max_products(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            manifest = Path(directory) / "manifest.json"
            _write_manifest(manifest, count=10)
            catalog = load_kidde_manifest(manifest)
            batch = select_manifest_batch(catalog, start_offset=3, batch_size=4)
            limited = select_manifest_batch(
                catalog, start_offset=3, batch_size=4, max_products=2
            )
        self.assertEqual([record.offset for record in batch.records], [3, 4, 5, 6])
        self.assertEqual((batch.start_offset, batch.end_offset), (3, 7))
        self.assertEqual([record.offset for record in limited.records], [3, 4])
        self.assertEqual(limited.end_offset, 5)

    def test_checkpoint_creation_resume_and_failed_record_retry(self) -> None:
        fixed = lambda: datetime(2026, 8, 18, 2, tzinfo=timezone.utc)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            manifest = root / "manifest.json"
            checkpoint_path = root / "checkpoint.json"
            _write_manifest(manifest, count=3)
            catalog = load_kidde_manifest(manifest)
            checkpoint = CatalogCheckpoint(checkpoint_path, clock=fixed)
            checkpoint.record(
                catalog.identity,
                _url(0),
                "succeeded",
                model_number="MODEL-0",
                manufacturer_sku="SKU-0",
                collection_run_id=77,
            )
            checkpoint.record(catalog.identity, _url(1), "failed")

            reloaded = CatalogCheckpoint(checkpoint_path)
            selection = select_manifest_batch(catalog, 0, 3)
            report = build_preflight_report(catalog, selection, reloaded, False, False, False)
            payload = json.loads(checkpoint_path.read_text())

        self.assertEqual(reloaded.successful_urls(catalog.identity), {_url(0)})
        self.assertEqual(report["selection"]["already_checkpointed"], 1)
        self.assertEqual(report["selection"]["would_attempt"], 2)
        record = payload["manifests"][catalog.identity.sha256]["records"][_url(0)]
        self.assertEqual(record["collection_run_id"], 77)
        self.assertEqual(record["processed_at"], "2026-08-18T02:00:00Z")

    def test_checkpoint_ignore_and_reset_intentionally_rerun_successes(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            manifest = root / "manifest.json"
            checkpoint_path = root / "checkpoint.json"
            _write_manifest(manifest, count=2)
            catalog = load_kidde_manifest(manifest)
            selection = select_manifest_batch(catalog, 0, 2)
            checkpoint = CatalogCheckpoint(checkpoint_path)
            checkpoint.record(catalog.identity, _url(0), "succeeded")

            ignored = build_preflight_report(catalog, selection, checkpoint, True, False, False)
            checkpoint.reset()
            reset = build_preflight_report(catalog, selection, checkpoint, False, False, False)

        self.assertEqual(ignored["selection"]["would_attempt"], 2)
        self.assertTrue(ignored["checkpoint"]["ignored"])
        self.assertEqual(reset["selection"]["already_checkpointed"], 0)
        self.assertEqual(reset["selection"]["would_attempt"], 2)

    def test_default_dry_run_never_constructs_collector_service_or_connection(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            manifest = Path(directory) / "manifest.json"
            checkpoint = Path(directory) / "checkpoint.json"
            _write_manifest(manifest, count=4)
            output = io.StringIO()
            with (
                patch(
                    "scripts.ingest_kidde_catalog.Settings.from_env",
                    return_value=SimpleNamespace(allow_azure_sql_writes=True),
                ),
                patch("scripts.ingest_kidde_catalog.KiddeProductCollector") as collector,
                patch("scripts.ingest_kidde_catalog.ProductIngestionService") as service,
                patch("src.database.connection.AzureSqlConnectionFactory.connect") as connect,
                redirect_stdout(output),
            ):
                exit_code = main(
                    [
                        "--manifest",
                        str(manifest),
                        "--checkpoint",
                        str(checkpoint),
                        "--batch-size",
                        "3",
                    ]
                )
        self.assertEqual(exit_code, 0)
        collector.assert_not_called()
        service.assert_not_called()
        connect.assert_not_called()
        report = json.loads(output.getvalue())
        self.assertEqual(report["selection"]["selected_records"], 3)
        self.assertEqual(report["selection"]["requiring_manual_review"], 1)
        self.assertTrue(report["safety"]["environment_writes_enabled"])
        self.assertFalse(report["safety"]["write_requested"])
        self.assertFalse(report["safety"]["azure_would_be_contacted"])

    def test_database_record_failure_does_not_stop_later_record(self) -> None:
        products = [normalize_product(_product(0)), normalize_product(_product(1))]
        repository, connection, cursor = Mock(), Mock(), Mock()
        repository.ingest_product.side_effect = [RuntimeError("temporary SQL failure"), 42]
        results: list[IngestionRecordResult] = []

        from src.database.ingestion import ProductIngestionService

        summary = ProductIngestionService._ingest_started_run(
            SimpleNamespace(repository=repository),
            connection,
            cursor,
            products,
            brand_id=1,
            source_id=2,
            run_id=3,
            on_record_result=results.append,
        )
        self.assertEqual((summary.records_succeeded, summary.records_failed), (1, 1))
        self.assertEqual(repository.ingest_product.call_count, 2)
        self.assertEqual([result.status for result in results], ["failed", "succeeded"])
        self.assertEqual(results[0].failure.stage, "database ingestion")
        self.assertEqual(results[0].failure.error_type, "RuntimeError")
        self.assertTrue(results[0].failure.retryable)
        self.assertEqual(results[0].failure.product_title, "Test Smoke Alarm 0")
        connection.rollback.assert_called_once()

    def test_manual_review_failure_reports_action_queue_and_non_retryable(self) -> None:
        product = normalize_product(_product(0)).model_copy(
            update={
                "requires_manual_review": True,
                "review_reason": "category could not be mapped to a seeded category",
            }
        )
        repository, connection, cursor = Mock(), Mock(), Mock()
        repository.queue_manual_review.return_value = ManualReviewQueueResult("reused", 91)

        from src.database.ingestion import ProductIngestionService

        summary = ProductIngestionService._ingest_started_run(
            SimpleNamespace(repository=repository),
            connection,
            cursor,
            [product],
            brand_id=1,
            source_id=2,
            run_id=3,
        )

        self.assertEqual((summary.records_succeeded, summary.records_failed), (0, 1))
        failure = summary.failures[0]
        self.assertEqual(failure.stage, "manual-review/blocking validation")
        self.assertEqual(failure.manual_review_action, "reused")
        self.assertEqual(failure.queue_id, 91)
        self.assertFalse(failure.retryable)
        repository.ingest_product.assert_not_called()

    def test_retryable_classification_distinguishes_transient_and_validation_failures(self) -> None:
        transient = build_record_failure(
            url=_url(0), stage="collection", error=TimeoutError("request timed out")
        )
        validation = build_record_failure(
            url=_url(1),
            stage="validation",
            error="category is not mapped",
            error_type="ValidationError",
        )
        access_block = build_record_failure(
            url=_url(2),
            stage="collection",
            error="Kidde.com returned HTTP 403",
            error_type="CollectionAccessError",
        )

        self.assertTrue(transient.retryable)
        self.assertFalse(validation.retryable)
        self.assertFalse(access_block.retryable)

    def test_failure_message_redacts_secrets_and_connection_values(self) -> None:
        failure = build_record_failure(
            url=_url(0),
            stage="database ingestion",
            error=RuntimeError(
                "Server=tcp:private.database.windows.net;Database=hub;"
                "Password=top-secret;token=abc123;Bearer xyz987"
            ),
        )
        rendered = json.dumps(failure.as_dict())

        for secret in ("private.database.windows.net", "top-secret", "abc123", "xyz987"):
            self.assertNotIn(secret, rendered)
        self.assertIn("[REDACTED]", rendered)

    def test_write_flag_is_blocked_without_environment_gate(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            manifest = Path(directory) / "manifest.json"
            _write_manifest(manifest, count=1)
            with (
                patch(
                    "scripts.ingest_kidde_catalog.Settings.from_env",
                    return_value=SimpleNamespace(allow_azure_sql_writes=False),
                ),
                patch("scripts.ingest_kidde_catalog.KiddeProductCollector") as collector,
                patch("scripts.ingest_kidde_catalog.ProductIngestionService") as service,
                redirect_stdout(io.StringIO()),
            ):
                exit_code = main(["--manifest", str(manifest), "--write-db"])
        self.assertEqual(exit_code, 3)
        collector.assert_not_called()
        service.assert_not_called()

    def test_collection_failure_does_not_stop_batch_and_results_checkpoint_immediately(self) -> None:
        class FakeCollector:
            source_name = "Kidde.com"
            brand_name = "Kidde"
            collector_name = "kidde_product_catalog"
            collector_version = "0.1.0"

            def __init__(self):
                self.calls: list[str] = []

            def collect_url(self, url: str) -> CollectedProduct:
                self.calls.append(url)
                if url == _url(1):
                    raise ValueError("temporary parse failure")
                return _product(int(url.rsplit("-", 1)[-1]))

        class FakeService:
            received = []

            def __init__(self, settings):
                pass

            def ingest(self, collector, products, **kwargs):
                self.received = products
                callback = kwargs["on_record_result"]
                for index, product in enumerate(products):
                    callback(
                        IngestionRecordResult(
                            product,
                            "succeeded",
                            88,
                            manual_review_action="created" if index == 0 else "reused",
                        )
                    )
                return IngestionSummary(88, 3, 2, 1, "partial", 1, 1)

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            manifest = root / "manifest.json"
            checkpoint_path = root / "checkpoint.json"
            _write_manifest(manifest, count=3)
            collector = FakeCollector()
            output = io.StringIO()
            with (
                patch(
                    "scripts.ingest_kidde_catalog.Settings.from_env",
                    return_value=SimpleNamespace(allow_azure_sql_writes=True),
                ),
                patch("scripts.ingest_kidde_catalog.KiddeProductCollector", return_value=collector),
                patch("scripts.ingest_kidde_catalog.ProductIngestionService", FakeService),
                redirect_stdout(output),
            ):
                exit_code = main(
                    [
                        "--manifest",
                        str(manifest),
                        "--checkpoint",
                        str(checkpoint_path),
                        "--batch-size",
                        "3",
                        "--write-db",
                    ]
                )
            checkpoint = CatalogCheckpoint(checkpoint_path)
            catalog = load_kidde_manifest(manifest)
            completed = checkpoint.successful_urls(catalog.identity)

        self.assertEqual(exit_code, 1)
        self.assertEqual(collector.calls, [_url(0), _url(1), _url(2)])
        self.assertEqual(completed, {_url(0), _url(2)})
        rendered = output.getvalue()
        self.assertIn('"manual_review_items_created": 1', rendered)
        self.assertIn('"manual_review_items_reused": 1', rendered)
        self.assertIn('"next_recommended_offset": 0', rendered)
        result = _json_documents(rendered)[-1]
        self.assertEqual((result["succeeded"], result["failed"]), (2, 1))
        self.assertEqual(len(result["failures"]), 1)
        failure = result["failures"][0]
        self.assertEqual(failure["url"], _url(1))
        self.assertEqual(failure["model_number"], "MODEL-1")
        self.assertEqual(failure["product_title"], "Manifest Product 1")
        self.assertEqual(failure["stage"], "parsing")
        self.assertEqual(failure["error_type"], "ValueError")
        self.assertFalse(failure["retryable"])


if __name__ == "__main__":
    unittest.main()
