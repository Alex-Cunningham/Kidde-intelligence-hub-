"""Synthetic, no-review-data checks for the report 274808 offline validator."""

import csv
import hashlib
import io
import unittest

from scripts.validate_august_network_pilot import EXPECTED_FIELDS, analyze


def source(rows, fields=EXPECTED_FIELDS):
    stream = io.StringIO(newline="")
    writer = csv.DictWriter(stream, fieldnames=fields, extrasaction="ignore")
    writer.writeheader()
    writer.writerows(rows)
    raw = stream.getvalue().encode("utf-8")
    return raw, hashlib.sha256(raw).hexdigest()


def row(**changes):
    values = dict.fromkeys(EXPECTED_FIELDS, "")
    values.update({
        "Network Destination (Destination Instance)": "retailer-a",
        "Review ID": "synthetic-review-1",
        "Review Submission Date": "2026-08-15",
        "Review First Moderated Date": "2026-08-16",
        "Overall Rating": "5",
        "Product ID": "synthetic-product-1",
    })
    values.update(changes)
    return values


class AugustNetworkPilotTests(unittest.TestCase):
    def check(self, rows, native=None, previous=None):
        raw, digest = source(rows)
        return analyze(raw, digest, native or set(), previous or set())

    def test_valid_rows_preserve_grain_and_do_not_promote_canonical_identity(self):
        first = row(**{"Response ID": "synthetic-response-1",
                       "Response Submission Date": "2026-08-17 12:13:14",
                       "# Days To Respond": "2", "Response Text": "sensitive synthetic response"})
        second = row(**{"Network Destination (Destination Instance)": "retailer-b",
                        "Review Submission Date": "2026-07-31"})
        result = self.check([first, second], {"synthetic-review-1"},
                            {("retailer-a", "synthetic-review-1")})
        self.assertEqual(result["status"], "SOURCE_OBSERVED_REVIEW_REQUIRED")
        self.assertEqual(result["distinct_destination_review_id_keys"], 2)
        self.assertEqual(result["review_id_strings_at_multiple_destinations"], 1)
        self.assertEqual(result["native_4450_exact_id_string_intersection"], 1)
        self.assertEqual(result["existing_909_destination_key_intersection"], 1)
        self.assertEqual(result["submission_dates_outside_requested_content_publish_window"], 1)
        self.assertEqual(result["approved_canonical_review_additions"], 0)
        serialized = str(result)
        self.assertNotIn("synthetic-review-1", serialized)
        self.assertNotIn("sensitive synthetic response", serialized)

    def test_duplicate_destination_key_and_conflicting_rating_hold(self):
        result = self.check([row(), row(**{"Overall Rating": "1"})])
        self.assertEqual(result["status"], "HOLD_SCHEMA_DATE_OR_GRAIN_ANOMALY")
        self.assertEqual(result["duplicate_destination_review_id_key_groups"], 1)
        self.assertEqual(result["validation_violations"]["same_destination_review_id_conflicting_rating"], 1)

    def test_bad_date_order_rating_and_response_hold(self):
        result = self.check([row(**{"Overall Rating": "4.5",
                                    "Review Submission Date": "2026-08-32",
                                    "Review First Moderated Date": "2026-08-01",
                                    "Response ID": "synthetic-response",
                                    "# Days To Respond": "-1"})])
        self.assertEqual(result["status"], "HOLD_SCHEMA_DATE_OR_GRAIN_ANOMALY")
        self.assertIn("malformed_review_submission_date", result["validation_violations"])
        self.assertIn("invalid_discrete_rating", result["validation_violations"])
        self.assertIn("response_id_without_valid_response_date", result["validation_violations"])
        self.assertIn("invalid_days_to_respond", result["validation_violations"])

    def test_moderation_precedes_submission_hold(self):
        result = self.check([row(**{"Review First Moderated Date": "2026-08-14"})])
        self.assertEqual(result["validation_violations"]["first_moderated_before_submission"], 1)
        self.assertEqual(result["status"], "HOLD_SOURCE_CHRONOLOGY_REVIEW")

    def test_wrong_hash_and_wrong_header_rejected(self):
        raw, digest = source([row()])
        with self.assertRaisesRegex(ValueError, "differs from independently recorded"):
            analyze(raw, "0" * 64, set(), set())
        bad, bad_digest = source([row()], EXPECTED_FIELDS[:-1])
        with self.assertRaisesRegex(ValueError, "15 selected fields"):
            analyze(bad, bad_digest, set(), set())

    def test_row_width_mismatch_rejected(self):
        raw, _ = source([row()])
        malformed = raw + b"retailer-a,only-two-cells\n"
        with self.assertRaisesRegex(ValueError, "malformed row width"):
            analyze(malformed, hashlib.sha256(malformed).hexdigest(), set(), set())

    def test_2000_row_cap_holds_even_if_rows_valid(self):
        rows = [row(**{"Review ID": f"synthetic-{n}"}) for n in range(2000)]
        result = self.check(rows)
        self.assertEqual(result["status"], "HOLD_POSSIBLE_2000_ROW_CAP")

    def test_overlap_fact_conflict_is_aggregate_only_and_holds(self):
        raw, digest = source([row()])
        previous = {("retailer-a", "synthetic-review-1"): {
            "source_product_id": "different-product", "source_product_name": "",
            "review_submission_date": "2026-08-15", "review_first_moderated_date": "2026-08-16",
            "rating": "5", "review_title": "", "review_text": "",
        }}
        result = analyze(raw, digest, set(), set(previous), previous)
        self.assertEqual(result["status"], "HOLD_SCHEMA_DATE_OR_GRAIN_ANOMALY")
        self.assertEqual(result["existing_909_shared_field_mismatches"], {"Product ID": 1})
        self.assertNotIn("different-product", str(result))


if __name__ == "__main__":
    unittest.main()
