from __future__ import annotations

import io
import json
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from scripts import apply_migration_006
from src.database.power_bi_serving_validation import (
    EXPECTED_V1_COUNTS,
    EXPECTED_VIEWS,
    validate_live_serving_views,
    validate_serving_sql,
)


MIGRATION = Path("sql/006_power_bi_serving_views.sql")
CONTRACT = Path("docs/power_bi_data_contract.md")


class PowerBiServingSqlContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.sql = MIGRATION.read_text(encoding="utf-8")

    def test_all_serving_views_are_transactional_and_one_batch_safe(self) -> None:
        result = validate_serving_sql(self.sql)
        self.assertTrue(result.passed, result.issues)
        self.assertEqual(set(result.view_names), set(EXPECTED_VIEWS))
        self.assertNotRegex(self.sql, r"(?im)^\s*GO\s*$")

    def test_structural_validation_detects_non_deterministic_latest_price(self) -> None:
        unsafe = self.sql.replace(
            "ORDER BY po.observed_at DESC, po.price_observation_id DESC",
            "ORDER BY po.observed_at DESC",
            1,
        )
        result = validate_serving_sql(unsafe)
        self.assertFalse(result.passed)
        self.assertTrue(any("price_observation_id" in issue for issue in result.issues))

    def test_review_and_theme_grains_are_separate(self) -> None:
        self.assertIn("OUTER APPLY", self.sql)
        self.assertIn("STRING_AGG", self.sql)
        self.assertIn("review_term_assignment_id", self.sql)
        self.assertIn("rating_evidence_type", self.sql)
        self.assertIn("current_retailer_aggregate_review_count", self.sql)

    def test_pair_contract_requires_one_sku_per_brand_and_guards_differences(self) -> None:
        self.assertIn(
            "COUNT(DISTINCT CASE WHEN brand_name = ''Kidde'' THEN product_sku_id END) = 1",
            self.sql,
        )
        self.assertIn(
            "COUNT(DISTINCT CASE WHEN brand_name = ''First Alert'' THEN product_sku_id END) = 1",
            self.sql,
        )
        self.assertIn("kidde_listing.current_price IS NOT NULL", self.sql)
        self.assertIn("fa_listing.current_price IS NOT NULL", self.sql)

    def test_documented_contract_has_grain_keys_relationships_and_limitations(self) -> None:
        text = CONTRACT.read_text(encoding="utf-8")
        for view in EXPECTED_VIEWS:
            self.assertIn(f"`dbo.{view}`", text)
        for token in ("Grain", "Stable key", "single-direction", "Known limitations"):
            self.assertIn(token, text)


class PowerBiServingMigrationCliTests(unittest.TestCase):
    def test_default_is_offline_dry_run(self) -> None:
        with (
            patch.object(apply_migration_006, "AzureSqlConnectionFactory") as factory,
            redirect_stdout(io.StringIO()) as output,
        ):
            result = apply_migration_006.main([])
        self.assertEqual(result, 0)
        factory.assert_not_called()
        self.assertFalse(json.loads(output.getvalue())["writes_enabled"])

    def test_write_requires_environment_gate_before_connection(self) -> None:
        with (
            patch.object(
                apply_migration_006.Settings,
                "from_env",
                return_value=SimpleNamespace(allow_azure_sql_writes=False),
            ),
            patch.object(apply_migration_006, "AzureSqlConnectionFactory") as factory,
            redirect_stdout(io.StringIO()),
        ):
            result = apply_migration_006.main(["--write-db"])
        self.assertEqual(result, 3)
        factory.assert_not_called()


class PowerBiServingLiveValidationTests(unittest.TestCase):
    def test_live_validator_is_select_only_and_dataset_scoped(self) -> None:
        cursor = ValidationCursor()
        report = validate_live_serving_views(cursor)
        self.assertTrue(report["validation_passed"], report["violations"])
        self.assertEqual(report["counts"]["reviews"], 58)
        self.assertEqual(report["counts"]["competitive_pairs"], 6)
        for query, _args in cursor.calls:
            self.assertTrue(query.lstrip().upper().startswith("SELECT"), query)


class ValidationCursor:
    def __init__(self) -> None:
        self.calls: list[tuple[str, tuple]] = []
        self._rows = []

    def execute(self, query: str, *args):
        self.calls.append((query, args))
        if "FROM sys.views" in query:
            self._rows = [(name,) for name in EXPECTED_VIEWS]
        elif "FROM sys.columns" in query:
            view = str(args[0])
            columns = {
                "dbo.vw_product_listing_current": (
                    "current_retailer_aggregate_review_count",
                    "current_aggregate_rating",
                    "aggregate_rating_evidence_type",
                    "retailer_review_count_evidence_type",
                    "latest_rating_review_observed_at_utc",
                ),
                "dbo.vw_review_evidence": (
                    "captured_review_rating",
                    "rating_evidence_type",
                    "theme_codes",
                    "deterministic_sentiment",
                ),
                "dbo.vw_intelligence_signals": (
                    "evidence_status",
                    "sample_size",
                    "review_evidence_count",
                    "metric_evidence_count",
                ),
            }[view]
            self._rows = [(column,) for column in columns]
        elif query.strip() == "SELECT COUNT_BIG(*) FROM dbo.vw_product_sku_master":
            self._rows = [(EXPECTED_V1_COUNTS["product_skus"],)]
        elif query.strip() == "SELECT COUNT_BIG(*) FROM dbo.vw_product_listing_current":
            self._rows = [(220,)]
        elif query.strip() == "SELECT COUNT_BIG(*) FROM dbo.vw_review_evidence":
            self._rows = [(EXPECTED_V1_COUNTS["reviews"],)]
        elif query.strip() == "SELECT COUNT_BIG(*) FROM dbo.vw_review_theme_facts":
            self._rows = [(EXPECTED_V1_COUNTS["theme_assignments"],)]
        elif query.strip() == "SELECT COUNT_BIG(*) FROM dbo.vw_intelligence_signals":
            self._rows = [(EXPECTED_V1_COUNTS["intelligence_signals"],)]
        elif query.strip() == "SELECT COUNT_BIG(*) FROM dbo.vw_intelligence_signal_evidence_facts":
            self._rows = [(EXPECTED_V1_COUNTS["signal_evidence_links"],)]
        elif query.strip() == "SELECT COUNT_BIG(*) FROM dbo.vw_competitive_product_pairs":
            self._rows = [(EXPECTED_V1_COUNTS["competitive_pairs"],)]
        else:
            self._rows = [(0,)]
        return self

    def fetchone(self):
        return self._rows[0] if self._rows else None

    def fetchall(self):
        return self._rows


if __name__ == "__main__":
    unittest.main()
