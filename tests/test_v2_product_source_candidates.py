import importlib.util
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "build_v2_product_source_candidates",
    ROOT / "scripts/build_v2_product_source_candidates.py",
)
builder = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(builder)


class ProductSourceCandidateTests(unittest.TestCase):
    def test_exact_code_is_still_only_a_candidate(self):
        receipt = builder.build()
        self.assertFalse(receipt["approved"])
        self.assertFalse(receipt["executable_crosswalk"])
        self.assertFalse(receipt["production_write_enabled"])
        self.assertEqual(receipt["source_population"]["union_source_product_ids"], 321)
        self.assertEqual(receipt["candidate_status_counts"]["exact_tier1_no_recorded_class_conflict_candidate"], 160)
        self.assertEqual(receipt["candidate_status_counts"]["exact_code_catalog_category_conflict"], 8)
        self.assertTrue(all(not row["v2_mapping_approved"] and not row["review_identity_link_inferred"] for row in receipt["source_product_candidates"]))

    def test_ring_conflict_remains_blocked_and_upc_does_not_link_reviews(self):
        receipt = builder.build()
        ring = next(row for row in receipt["source_product_candidates"] if row["source_product_id"] == "RGCUDR-RW")
        self.assertEqual(ring["candidate_status"], "blocked_existing_conflict")
        self.assertFalse(ring["v2_mapping_approved"])
        self.assertFalse(receipt["ring_conflict"]["second_spelling_RGUCDR_RW_in_catalog"])
        self.assertEqual(receipt["upc_candidate_topology"]["review_identity_links_approved"], 0)
        self.assertEqual(receipt["unified_native_source_product_rows"], 182)
        self.assertEqual(receipt["unified_network_source_product_rows"], 143)

    def test_catalog_category_conflict_overrides_tier_one_match(self):
        catalog = {"Brand": "Kidde", "Model Number": "X", "Category": "Combination Alarms"}
        model = {"candidate_model_key": "Kidde|X", "tier": "TIER_1_EXACT", "mapping_status": "candidate", "product_class": "Smoke Alarm", "product_class_disagreement": False}
        status, matched = builder.classification(catalog, {("kidde", "x"): [model]})
        self.assertEqual(status, "exact_code_catalog_category_conflict")
        self.assertIs(matched, model)


if __name__ == "__main__":
    unittest.main()
