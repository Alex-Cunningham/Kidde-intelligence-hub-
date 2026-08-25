from __future__ import annotations

import json
import unittest
from datetime import datetime, timezone
from pathlib import Path

from src.intelligence.backend_v1 import (
    EvidenceStatus,
    analyze_review_evidence,
    assess_population,
    classify_sentiment,
    classify_themes,
    substantive_output,
)
from src.intelligence.persistence import validate_persistence_manifest


EVIDENCE = Path("exports/preliminary_findings_2026-08-22.json")


def load_evidence() -> dict:
    return json.loads(EVIDENCE.read_text(encoding="utf-8"))


def analyzed() -> dict:
    return analyze_review_evidence(
        load_evidence(), execution_timestamp=datetime(2026, 8, 24, 12, tzinfo=timezone.utc)
    )


def population_rows(
    count: int,
    *,
    products: int = 1,
    sources: int = 1,
    calculated: int = 0,
    brands: int = 1,
) -> list[dict]:
    return [
        {
            "review_id": f"r{i}",
            "brand": f"brand-{i % brands}",
            "model_sku": f"sku-{i % products}",
            "source": f"source-{i % sources}",
            "rating_evidence_type": "calculated" if i < calculated else "source_observed",
        }
        for i in range(count)
    ]


class BackendV1ClassificationTests(unittest.TestCase):
    def test_sentiment_thresholds_and_missing(self) -> None:
        self.assertEqual(classify_sentiment(5).value, "positive")
        self.assertEqual(classify_sentiment(4).value, "positive")
        self.assertEqual(classify_sentiment(3).value, "neutral")
        self.assertEqual(classify_sentiment(2).value, "negative")
        self.assertEqual(classify_sentiment(None).value, "unknown")

    def test_calculated_rating_stays_labeled(self) -> None:
        result = analyzed()
        calculated = [row for row in result["sentiment_results"] if row["rating_evidence_type"] == "calculated"]
        self.assertEqual(len(calculated), 19)
        self.assertTrue(all(row["classification"] == "positive" for row in calculated))
        self.assertNotIn("source_observed", {row["rating_evidence_type"] for row in calculated})

    def test_theme_rules_can_assign_multiple_themes(self) -> None:
        themes = classify_themes(
            "Good price, simple install",
            "Easy to install with a sealed 10-year battery for peace of mind.",
        )
        self.assertEqual(
            set(themes),
            {"installation_setup", "ten_year_battery_convenience", "value_price", "safety_peace_of_mind"},
        )

    def test_obvious_substring_false_positives_are_withheld(self) -> None:
        themes = classify_themes(None, "A wireless lifestyle brand with a lively color.")
        self.assertEqual(themes, ())

    def test_display_confusion_requires_context(self) -> None:
        self.assertNotIn("display_status_confusion", classify_themes(None, "The digital display is clear."))
        self.assertIn("display_status_confusion", classify_themes(None, "I assumed the digital readout was CO, but it is a glorified thermometer."))


class BackendV1MetricAndLineageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.result = analyzed()

    def test_theme_counts_reconcile_to_exact_review_ids(self) -> None:
        known = {row["review_id"] for row in self.result["sentiment_results"]}
        for theme in self.result["theme_results"]:
            self.assertEqual(theme["review_count"], len(theme["review_ids"]))
            self.assertTrue(set(theme["review_ids"]).issubset(known))

    def test_metric_denominators_and_lineage(self) -> None:
        overall = [
            row for row in self.result["calculated_metrics"]
            if row["scope_type"] == "dataset" and row["scope_reference"] == "approved_12_product_panel"
        ]
        captured = next(row for row in overall if row["metric_code"] == "captured_review_count")
        installation = next(row for row in overall if row["metric_code"] == "theme.installation_setup.mention_percentage")
        self.assertEqual(captured["numeric_value"], 58)
        self.assertEqual(captured["denominator"], 58)
        self.assertEqual(installation["numerator"], 30)
        self.assertEqual(installation["denominator"], 58)
        self.assertEqual(len(installation["evidence_review_ids"]), 30)

    def test_captured_count_is_not_retailer_aggregate_count(self) -> None:
        aggregate_total = sum(row["retailer_reported_aggregate_review_count"] for row in load_evidence()["rating_review_count_comparison"])
        metric = next(row for row in self.result["calculated_metrics"] if row["metric_code"] == "captured_review_count" and row["scope_type"] == "dataset")
        self.assertEqual(metric["numeric_value"], 58)
        self.assertNotEqual(metric["numeric_value"], aggregate_total)

    def test_every_signal_has_review_and_metric_lineage(self) -> None:
        known_reviews = {row["review_id"] for row in self.result["sentiment_results"]}
        known_metrics = {row["calculation_key"] for row in self.result["calculated_metrics"]}
        for signal in self.result["intelligence_signals"]:
            self.assertTrue(signal["supporting_review_ids"])
            self.assertTrue(signal["supporting_calculated_metric_keys"])
            self.assertTrue(set(signal["supporting_review_ids"]).issubset(known_reviews))
            self.assertTrue(set(signal["supporting_calculated_metric_keys"]).issubset(known_metrics))

    def test_sparse_reliability_evidence_is_withheld_as_signal(self) -> None:
        titles = {row["title"] for row in self.result["intelligence_signals"]}
        self.assertFalse(any("failure" in title.casefold() or "nuisance" in title.casefold() for title in titles))
        insufficient_codes = {row.get("theme_code") for row in self.result["insufficient_evidence_results"]}
        self.assertIn("early_failure_short_life", insufficient_codes)
        self.assertIn("nuisance_random_alarms", insufficient_codes)


class BackendV1SufficiencyTests(unittest.TestCase):
    def test_sku_level_sufficient_threshold(self) -> None:
        result = assess_population("product_sku", population_rows(10, sources=2))
        self.assertEqual(result["status"], EvidenceStatus.SUFFICIENT.value)

    def test_category_directional_threshold(self) -> None:
        result = assess_population("category", population_rows(12, products=4, sources=2))
        self.assertEqual(result["status"], EvidenceStatus.DIRECTIONAL.value)

    def test_brand_level_current_sample_is_insufficient(self) -> None:
        result = assess_population("brand", population_rows(32, products=6, sources=4))
        self.assertEqual(result["status"], EvidenceStatus.INSUFFICIENT.value)

    def test_source_concentration_downgrades_sufficient_sku(self) -> None:
        result = assess_population("product_sku", population_rows(10, sources=1))
        self.assertEqual(result["status"], EvidenceStatus.DIRECTIONAL.value)

    def test_calculated_rating_concentration_downgrades(self) -> None:
        result = assess_population("product_sku", population_rows(10, sources=2, calculated=8))
        self.assertEqual(result["status"], EvidenceStatus.DIRECTIONAL.value)
        self.assertTrue(any("calculated" in reason for reason in result["reasons"]))

    def test_current_brand_scopes_are_explicitly_insufficient(self) -> None:
        result = analyzed()
        brands = [row for row in result["evidence_sufficiency_results"] if row["scope_type"] == "brand"]
        self.assertEqual({row["status"] for row in brands}, {EvidenceStatus.INSUFFICIENT.value})


class BackendV1DeterminismAndReconciliationTests(unittest.TestCase):
    def test_substantive_output_is_identical_across_run_times(self) -> None:
        first = analyze_review_evidence(load_evidence(), execution_timestamp=datetime(2026, 8, 24, 1, tzinfo=timezone.utc))
        second = analyze_review_evidence(load_evidence(), execution_timestamp=datetime(2026, 8, 24, 2, tzinfo=timezone.utc))
        self.assertEqual(substantive_output(first), substantive_output(second))

    def test_preliminary_finding_reconciliation_is_governed(self) -> None:
        rows = analyzed()["preliminary_finding_reconciliation"]
        self.assertEqual(len(rows), 5)
        self.assertEqual(rows[0]["status"], "REPRODUCED")
        self.assertEqual(rows[0]["governed_result"], "30 reviews were assigned; largest governed theme count is 30.")
        self.assertEqual(rows[3]["status"], "PARTIALLY_REPRODUCED")
        self.assertEqual(rows[4]["status"], "PARTIALLY_REPRODUCED")
        self.assertTrue(all(row["supporting_review_ids"] for row in rows))

    def test_signals_include_qualified_sku_and_category_scopes_but_no_brand_scope(self) -> None:
        signals = analyzed()["intelligence_signals"]
        scope_types = {row["scope_type"] for row in signals}
        self.assertIn("product_sku", scope_types)
        self.assertIn("category", scope_types)
        self.assertNotIn("brand", scope_types)

    def test_persistence_manifest_validates_without_database_contact(self) -> None:
        result = analyzed()
        manifest = validate_persistence_manifest(result)
        self.assertTrue(manifest["valid"])
        self.assertEqual(manifest["review_analysis_count"], 58)
        self.assertEqual(manifest["calculated_metric_count"], 492)


if __name__ == "__main__":
    unittest.main()
