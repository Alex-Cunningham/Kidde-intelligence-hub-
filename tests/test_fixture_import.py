from __future__ import annotations

import json
import tempfile
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from scripts.import_product_fixture import main
from src.processing.fixture_loader import FixtureLoadError, load_product_fixture
from src.processing.normalization import normalize_product


SAMPLE_PATH = Path(__file__).resolve().parents[1] / "data/manual/lowes_first_alert_sample.json"


class FixtureImportTests(unittest.TestCase):
    def test_fixture_parses_into_collected_product(self) -> None:
        products = load_product_fixture(SAMPLE_PATH)
        self.assertEqual(len(products), 1)
        self.assertEqual(products[0].brand_name, "First Alert")
        self.assertEqual(products[0].source_product_id, "986244")
        self.assertEqual(products[0].model_number, "1039752-CO710-6")
        self.assertEqual(len(products[0].specifications), 3)

    def test_fixture_uses_existing_normalization(self) -> None:
        normalized = normalize_product(load_product_fixture(SAMPLE_PATH)[0])
        self.assertEqual(normalized.category_name, "Carbon Monoxide Alarm")
        self.assertEqual(normalized.normalized_model_number, "1039752-CO710-6")
        self.assertFalse(normalized.requires_manual_review)
        self.assertTrue(any(spec.name == "Key Features" for spec in normalized.specifications))

    def test_malformed_fixture_fails_safely(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "bad.json"
            path.write_text(json.dumps({"title": "Missing required fields"}), encoding="utf-8")
            with self.assertRaises(FixtureLoadError):
                load_product_fixture(path)

    def test_default_dry_run_cannot_construct_ingestion_service(self) -> None:
        output = StringIO()
        with patch(
            "scripts.import_product_fixture.ProductIngestionService"
        ) as ingestion_service, redirect_stdout(output):
            exit_code = main(["--file", str(SAMPLE_PATH)])
        self.assertEqual(exit_code, 0)
        ingestion_service.assert_not_called()
        rendered = json.loads(output.getvalue())
        self.assertEqual(rendered["mode"], "dry_run")
        self.assertEqual(rendered["records"][0]["resolved_source"]["natural_key"], "Lowe's")

    def test_write_flag_is_blocked_when_environment_gate_is_false(self) -> None:
        with (
            patch(
                "scripts.import_product_fixture.Settings.from_env",
                return_value=SimpleNamespace(allow_azure_sql_writes=False),
            ),
            patch("scripts.import_product_fixture.ProductIngestionService") as ingestion_service,
            redirect_stdout(StringIO()),
        ):
            exit_code = main(["--file", str(SAMPLE_PATH), "--write-db"])
        self.assertEqual(exit_code, 3)
        ingestion_service.assert_not_called()


if __name__ == "__main__":
    unittest.main()
