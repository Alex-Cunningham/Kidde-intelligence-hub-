from __future__ import annotations

import json
import tempfile
import unittest
from contextlib import contextmanager, redirect_stdout
from copy import deepcopy
from io import StringIO
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from scripts.import_product_fixture import FixtureRunSource, main
from src.database.ingestion import ProductIngestionService
from src.processing.fixture_loader import load_product_fixture_batch
from src.processing.ingestion_preview import build_batch_ingestion_preview
from src.processing.normalization import normalize_product


ROOT = Path(__file__).resolve().parents[1]
SAMPLE = json.loads((ROOT / "data/manual/lowes_first_alert_sample.json").read_text())
BATCH_PATH = ROOT / "data/manual/lowes_first_alert_batch.json"


class BatchFixtureImportTests(unittest.TestCase):
    def _write_fixture(self, records: list[dict]) -> Path:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        path = Path(directory.name) / "batch.json"
        path.write_text(json.dumps(records), encoding="utf-8")
        return path

    def test_multi_record_fixture_parsing_uses_collected_product_model(self) -> None:
        loaded = load_product_fixture_batch(BATCH_PATH)
        self.assertEqual(loaded.input_records, 4)
        self.assertEqual(len(loaded.products), 4)
        self.assertFalse(loaded.rejected_records)
        self.assertFalse(loaded.products[0].raw_metadata["fixture_metadata"]["test_only"])
        self.assertTrue(loaded.products[1].raw_metadata["fixture_metadata"]["test_only"])

    def test_mixed_valid_invalid_records_are_isolated(self) -> None:
        loaded = load_product_fixture_batch(
            self._write_fixture([SAMPLE, {"title": "invalid record"}, "not an object", SAMPLE])
        )
        self.assertEqual(loaded.input_records, 4)
        self.assertEqual(len(loaded.products), 2)
        self.assertEqual(loaded.rejected_records[0].record_index, 2)
        self.assertEqual(loaded.rejected_records[1].record_index, 3)

    def test_duplicate_batch_identities_match_and_suppress_observations(self) -> None:
        loaded = load_product_fixture_batch(self._write_fixture([SAMPLE, deepcopy(SAMPLE)]))
        products = [normalize_product(item) for item in loaded.products]
        preview = build_batch_ingestion_preview(products, loaded.input_records, [])
        self.assertEqual(preview["records"][0]["product"], "create_or_match_database")
        self.assertEqual(preview["records"][1]["product"], "match_in_batch")
        self.assertEqual(preview["records"][1]["sku"], "match_in_batch")
        self.assertEqual(preview["records"][1]["listing"], "match_in_batch")
        self.assertEqual(preview["records"][1]["price_observation"], "suppress")
        self.assertEqual(preview["records"][1]["rating_observation"], "suppress")

    def test_changed_batch_observation_is_appended(self) -> None:
        changed = deepcopy(SAMPLE)
        changed["price"] = "53.98"
        changed["review_count"] = 240
        loaded = load_product_fixture_batch(self._write_fixture([SAMPLE, changed]))
        preview = build_batch_ingestion_preview(
            [normalize_product(item) for item in loaded.products], loaded.input_records, []
        )
        self.assertEqual(preview["records"][1]["price_observation"], "append")
        self.assertEqual(preview["records"][1]["rating_observation"], "append")

    def test_dry_run_reports_mixed_batch_without_constructing_service(self) -> None:
        path = self._write_fixture([SAMPLE, {"title": "invalid record"}])
        output = StringIO()
        with patch("scripts.import_product_fixture.ProductIngestionService") as service, redirect_stdout(output):
            exit_code = main(["--file", str(path)])
        self.assertEqual(exit_code, 0)
        service.assert_not_called()
        summary = json.loads(output.getvalue())["summary"]
        self.assertEqual(summary["input_records"], 2)
        self.assertEqual(summary["valid_records"], 1)
        self.assertEqual(summary["rejected_records"], 1)

    def test_test_only_record_is_counted_failed_before_repository_write(self) -> None:
        product = normalize_product(load_product_fixture_batch(BATCH_PATH).products[1])
        repository = Mock()
        connection = Mock()
        cursor = Mock()
        summary = ProductIngestionService._ingest_started_run(
            SimpleNamespace(repository=repository),
            connection,
            cursor,
            [product],
            brand_id=1,
            source_id=2,
            run_id=3,
        )
        self.assertEqual(summary.records_processed, 1)
        self.assertEqual(summary.records_succeeded, 0)
        self.assertEqual(summary.records_failed, 1)
        self.assertEqual(summary.status, "failed")
        repository.ingest_product.assert_not_called()
        repository.queue_manual_review.assert_not_called()

    def test_ingest_accounts_for_loader_rejections_in_one_run(self) -> None:
        product = normalize_product(load_product_fixture_batch(BATCH_PATH).products[0])
        repository = Mock()
        connection = Mock()
        cursor = Mock()
        repository.resolve_source.return_value = 2
        repository.resolve_brand.return_value = 1
        repository.start_run.return_value = 9

        class Factory:
            @contextmanager
            def connect(self):
                connection.cursor.return_value = cursor
                yield connection

        service = ProductIngestionService.__new__(ProductIngestionService)
        service.repository = repository
        service.connection_factory = Factory()
        summary = service.ingest(
            FixtureRunSource(), [product], rejected_records=1, rejection_errors=["record 2 invalid"]
        )
        self.assertEqual(summary.collection_run_id, 9)
        self.assertEqual(summary.records_processed, 2)
        self.assertEqual(summary.records_succeeded, 1)
        self.assertEqual(summary.records_failed, 1)
        self.assertEqual(summary.status, "partial")
        repository.start_run.assert_called_once()
        repository.ingest_product.assert_called_once()

    def test_service_constructor_preserves_environment_write_gate(self) -> None:
        with self.assertRaises(PermissionError):
            ProductIngestionService(SimpleNamespace(allow_azure_sql_writes=False))


if __name__ == "__main__":
    unittest.main()
