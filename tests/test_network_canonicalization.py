"""Synthetic identity checks; no customer review content or IDs."""

import importlib.util
from pathlib import Path
import unittest


spec = importlib.util.spec_from_file_location("network_identity_analysis", Path(__file__).resolve().parents[1] / "scripts" / "analyze_network_canonicalization.py")
analysis = importlib.util.module_from_spec(spec)
spec.loader.exec_module(analysis)


def native(review_id, title="Title", body="Distinct long content", rating=5):
    return {"review_id": review_id, "title": title, "review_text": body,
            "rating": rating, "source_kind": "bazaarvoice_native_ui",
            "ui_displayed_posted_date": "2024-08-02"}


def network(review_id, destination="shop-a", title="Title", body="Distinct long content",
            rating=5, submitted="2024-08-02"):
    return {"external_review_id": review_id, "destination_instance": destination,
            "review_title": title, "review_text": body, "rating": rating,
            "review_submission_date": submitted}


class IdentityTests(unittest.TestCase):
    def test_exact_id_overlap_is_counted_without_promoting_network_candidates(self):
        result = analysis.identity_analysis([native("A")], [network("A")])
        self.assertEqual(result["NATIVE_NETWORK_OVERLAP"]["exact_review_id_count"], 1)
        self.assertEqual(result["CANONICAL_NETWORK_ONLY_REVIEWS"]["candidate_count_with_distinct_network_review_ids"], 0)
        self.assertEqual(result["CANONICAL_NETWORK_ONLY_REVIEWS"]["verified_count"], 0)

    def test_same_content_different_ids_remains_unresolved(self):
        rows = [network("B", "shop-a"), network("C", "shop-a")]
        result = analysis.identity_analysis([native("A")], rows)
        self.assertEqual(result["NATIVE_NETWORK_OVERLAP"]["exact_review_id_count"], 0)
        self.assertEqual(result["NATIVE_NETWORK_OVERLAP"]["exact_normalized_title_body_rating_signature_count"], 1)
        self.assertEqual(result["UNRESOLVED_NETWORK_ROWS"]["rows_in_repeated_groups"], 2)
        self.assertEqual(result["UNRESOLVED_NETWORK_ROWS"]["rows"], 2)
        self.assertEqual(result["CANONICAL_NETWORK_ONLY_REVIEWS"]["verified_count"], 0)

    def test_same_id_two_destinations_is_two_observations_one_network_id(self):
        result = analysis.identity_analysis([native("A", body="Native only")],
                                            [network("B", "shop-a"), network("B", "shop-b")])
        observations = result["NETWORK_DESTINATION_OBSERVATIONS"]
        self.assertEqual(observations["rows"], 2)
        self.assertEqual(observations["distinct_network_review_ids"], 1)
        self.assertEqual(observations["same_review_id_across_destinations_in_sample"], 1)
        self.assertEqual(result["UNRESOLVED_NETWORK_ROWS"]["rows_in_repeated_groups"], 0)

    def test_same_destination_review_id_repetition_fails_closed(self):
        with self.assertRaisesRegex(ValueError, "destination/Review ID"):
            analysis.identity_analysis([native("A")], [network("B"), network("B")])

    def test_short_body_hint_with_different_title_is_not_exact_match(self):
        result = analysis.identity_analysis([native("A", title="Native", body="Works well")],
                                            [network("B", title="Network", body=" works  WELL ")])
        hints = result["NATIVE_NETWORK_OVERLAP"]
        self.assertEqual(hints["body_rating_only_hint_count"], 1)
        self.assertEqual(hints["exact_normalized_title_body_rating_signature_count"], 0)
        self.assertFalse(hints["content_hints_used_as_identity"])


if __name__ == "__main__":
    unittest.main()
