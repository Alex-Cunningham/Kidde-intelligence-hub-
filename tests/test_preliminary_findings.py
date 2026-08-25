from __future__ import annotations

import copy
import json
import unittest
from pathlib import Path

from src.intelligence.preliminary_findings import analyze_panel, validate_panel


FIXTURE = Path("data/manual/preliminary_findings_panel.json")


def load_panel() -> dict:
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


class PreliminaryFindingsTests(unittest.TestCase):
    def test_panel_has_two_products_per_brand_and_category(self) -> None:
        panel = load_panel()
        validate_panel(panel)
        result = analyze_panel(panel)
        self.assertEqual(result["dataset_coverage"]["product_count"], 12)
        self.assertEqual(result["dataset_coverage"]["brands"], {"Kidde": 6, "First Alert": 6})

    def test_aggregate_and_captured_review_counts_are_separate(self) -> None:
        result = analyze_panel(load_panel())
        row = result["rating_review_count_comparison"][0]
        self.assertIn("retailer_reported_aggregate_review_count", row)
        self.assertIn("captured_review_count", row)
        self.assertGreaterEqual(
            row["retailer_reported_aggregate_review_count"], row["captured_review_count"]
        )

    def test_theme_metrics_are_traceable_to_review_ids(self) -> None:
        result = analyze_panel(load_panel())
        rows = result["positive_themes_by_brand_category"] + result["negative_friction_themes_by_brand_category"]
        self.assertTrue(rows)
        self.assertTrue(all(row["review_count"] == len(row["review_ids"]) for row in rows))

    def test_review_collection_coverage_is_traceable(self) -> None:
        result = analyze_panel(load_panel())
        coverage = result["dataset_coverage"]
        self.assertEqual(coverage["captured_review_count"], 58)
        self.assertEqual(sum(coverage["reviews_by_brand"].values()), 58)
        self.assertEqual(sum(coverage["reviews_by_category"].values()), 58)
        self.assertEqual(sum(coverage["reviews_by_source"].values()), 58)
        self.assertEqual(len(coverage["products_below_15_reviews"]), 12)

    def test_every_review_preserves_source_and_capture_fields(self) -> None:
        result = analyze_panel(load_panel())
        for review in result["review_evidence"]:
            self.assertTrue(review["source"])
            self.assertTrue(review["source_url"])
            self.assertTrue(review["capture_timestamp"])
            self.assertIn(review["rating_evidence_type"], {"observed_fact", "calculated_metric"})

    def test_client_conclusions_are_withheld_in_collection_only_mode(self) -> None:
        result = analyze_panel(load_panel())
        self.assertEqual(result["client_conclusions_status"], "withheld for review-expansion phase")
        self.assertEqual(result["potential_kidde_strengths"], [])
        self.assertEqual(result["consumer_recommendations"], [])

    def test_invalid_panel_size_is_rejected(self) -> None:
        panel = copy.deepcopy(load_panel())
        panel["products"].pop()
        with self.assertRaisesRegex(ValueError, "exactly 12"):
            validate_panel(panel)


if __name__ == "__main__":
    unittest.main()
