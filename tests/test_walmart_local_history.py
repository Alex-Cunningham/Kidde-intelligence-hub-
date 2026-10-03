import hashlib
import json
import tempfile
import unittest
from datetime import date
from pathlib import Path

from scripts.build_walmart_local_history import ROOT, build, verified_source_record


class WalmartLocalHistoryTests(unittest.TestCase):
    def test_saved_source_spec_rebuilds_same_sealed_slice(self):
        spec = ROOT / "data/reference/walmart_local_history_source_spec_2026-10-03.json"
        out = ROOT / "data/raw/walmart_local_history/2026-10-03"
        if not spec.exists() or not (out / "all_observations.jsonl").exists() or not (out / "serving_since_2024.jsonl").exists():
            self.skipTest("local source spec or governed output absent")
        source_spec = json.loads(spec.read_text())
        for source in source_spec["sources"]:
            batch = ROOT / source["path"]
            validation = ROOT / source["validation_path"]
            if not batch.exists() or not validation.exists():
                self.skipTest("private batch or validation evidence absent")
            if any(not Path(row["raw_evidence_reference"]).exists() for row in json.loads(batch.read_text())["reviews"]):
                self.skipTest("private raw page evidence absent")
        all_bytes, serving_bytes, summary_bytes = build(spec, date(2026, 10, 3), out)
        self.assertEqual(all_bytes, (out / "all_observations.jsonl").read_bytes())
        self.assertEqual(serving_bytes, (out / "serving_since_2024.jsonl").read_bytes())
        self.assertEqual(summary_bytes, (ROOT / "exports/walmart_local_history_2026-10-03.json").read_bytes())
        summary = json.loads(summary_bytes)
        self.assertEqual(summary["counts"]["raw_record_drillthrough_verified"], 368)
        self.assertEqual(summary["period_rating_metrics"]["before_2024_09_01"]["observed_rows_in_local_slice"], 20)
        self.assertEqual(summary["period_rating_metrics"]["from_2024_09_01"]["observed_rows_in_local_slice"], 325)
        self.assertEqual(summary["serving_end_exclusive"], "2026-10-04")

    def test_changed_batch_hash_fails_before_output(self):
        spec_path = ROOT / "data/reference/walmart_local_history_source_spec_2026-10-03.json"
        if not spec_path.exists():
            self.skipTest("local source spec absent")
        source = json.loads(spec_path.read_text())
        if not (ROOT / source["sources"][0]["path"]).exists():
            self.skipTest("private batch evidence absent")
        source["sources"][0]["expected_file_sha256"] = "0" * 64
        with tempfile.TemporaryDirectory() as temp:
            spec = Path(temp) / "spec.json"
            spec.write_text(json.dumps(source))
            with self.assertRaisesRegex(ValueError, "batch file hash mismatch"):
                build(spec, date(2026, 10, 3), Path(temp) / "out")

    def test_raw_review_rating_and_date_must_match(self):
        with tempfile.TemporaryDirectory() as temp:
            local_root = Path(temp)
            folder = local_root / "data/raw/walmart"
            folder.mkdir(parents=True)
            page = folder / "page.json"
            raw = {"props": {"pageProps": {"initialData": {"data": {"reviews": {
                "customerReviews": [{"reviewId": "synthetic-1", "reviewSubmissionTime": "2/3/2025", "rating": 4}]
            }}}}}}
            page.write_text(json.dumps(raw))
            review = {"external_review_id": "synthetic-1", "review_date": "2025-02-03", "rating": "4",
                      "raw_evidence_reference": str(page),
                      "raw_evidence": {"evidence_sha256": hashlib.sha256(page.read_bytes()).hexdigest()}}
            relative, matched = verified_source_record(review, local_root, {})
            self.assertEqual(relative, page.relative_to(local_root))
            self.assertEqual(matched["rating"], 4)
            review["rating"] = "1"
            with self.assertRaisesRegex(ValueError, "source rating differs"):
                verified_source_record(review, local_root, {})
            review["rating"] = "4"
            review["review_date"] = "2025-02-04"
            with self.assertRaisesRegex(ValueError, "source submission date differs"):
                verified_source_record(review, local_root, {})
            review["review_date"] = "2025-02-03"
            raw["props"]["pageProps"]["initialData"]["data"]["reviews"]["customerReviews"][0]["rating"] = 4.5
            page.write_text(json.dumps(raw))
            review["raw_evidence"]["evidence_sha256"] = hashlib.sha256(page.read_bytes()).hexdigest()
            with self.assertRaisesRegex(ValueError, "unsupported source rating"):
                verified_source_record(review, local_root, {})


if __name__ == "__main__":
    unittest.main()
