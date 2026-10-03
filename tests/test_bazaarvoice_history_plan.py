import csv
import hashlib
import json
import tempfile
import unittest
from datetime import date
from pathlib import Path

from src.processing.bazaarvoice_staging.history_plan import build_plan, canonical_bytes, resume_decision
from src.processing.bazaarvoice_staging.stage import stage


class HistoryPlanTests(unittest.TestCase):
    def make_run(self, root, name, submitted="2026-08-01", rating="5", network=False):
        catalog = root / "catalog.csv"
        catalog.write_text("Product ID\np\n")
        row = {"Review ID": "synthetic-review", "Review Submission Date": submitted,
               "Review First Moderated Date": "2026-09-01", "Overall Rating": rating, "Product ID": "p"}
        if network:
            row["Network Destination (Destination Instance)"] = "synthetic-destination"
        source = root / "synthetic.csv"
        with source.open("w", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=list(row))
            writer.writeheader()
            writer.writerow(row)
        stage(native_paths=[] if network else [source], network_paths=[source] if network else [],
              catalog_path=catalog, output_root=root / "runs", run_id=name)
        return root / "runs" / name

    def test_calendar_missing_null_leap_day_and_cutoff(self):
        with tempfile.TemporaryDirectory() as tmp:
            plan = build_plan(as_of=date(2026, 10, 2), runs_root=Path(tmp) / "absent")
            self.assertEqual(plan["summary"]["batches"], 68)
            self.assertFalse(plan["historical_export_readiness_assessed_by_planner"])
            self.assertFalse(plan["acquisition_authorized_by_plan"])
            self.assertEqual(plan["acquisition_decision_reference"], "data/manual/current_state.json")
            self.assertTrue(all(b["observed_distinct_identities"] is None for b in plan["batches"]))
            feb = next(b for b in plan["batches"] if b["batch_id"] == "bv-native-2024-02")
            self.assertEqual(feb["submission_end_exclusive"], "2024-03-01")
            self.assertEqual(plan["batches"][-1]["submission_end_exclusive"], "2026-10-03")
            self.assertTrue(plan["batches"][-1]["partial_calendar_month"])

    def test_deterministic_manifest_and_safe_fields(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.make_run(root, "a")
            plan = build_plan(as_of=date(2026, 10, 2), runs_root=root / "runs")
            self.assertEqual(canonical_bytes(plan), canonical_bytes(build_plan(as_of=date(2026, 10, 2), runs_root=root / "runs")))
            text = canonical_bytes(plan).decode()
            self.assertNotIn("synthetic-review", text)
            self.assertNotIn(str(root), text)
            for original in plan["batches"]:
                batch = dict(original)
                digest = batch.pop("batch_manifest_sha256")
                self.assertEqual(digest, hashlib.sha256(canonical_bytes(batch)).hexdigest())
            august = next(b for b in plan["batches"] if b["batch_id"] == "bv-native-2026-08")
            self.assertEqual(august["observed_distinct_identities"], 1)
            self.assertFalse(august["complete"])
            self.assertEqual(plan["summary"]["unavailable_batches"], 67)

    def test_duplicate_resume_and_conflict_hold(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.make_run(root, "a")
            self.make_run(root, "b")
            self.make_run(root, "c", rating="1")
            plan = build_plan(as_of=date(2026, 10, 2), runs_root=root / "runs")
            self.assertEqual(plan["summary"]["cross_run_duplicate_observations"], 1)
            self.assertEqual(plan["summary"]["cross_run_conflicting_identities"], 1)
            self.assertTrue(all(b["validation_state"] == "HOLD_IDENTITY_CONFLICT" for b in plan["batches"]))

    def test_tamper_and_incomplete_runs_do_not_count(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            run = self.make_run(root, "a")
            self.assertEqual(resume_decision(run), "REUSE_VERIFIED_SEAL")
            output = run / "staged.jsonl"
            output.chmod(0o644)
            output.write_text("tampered")
            self.assertEqual(resume_decision(run), "HOLD_INTEGRITY_FAILURE")
            (root / "runs" / "incomplete").mkdir()
            self.assertEqual(resume_decision(root / "runs" / "incomplete"), "HOLD_INCOMPLETE_OR_INVALID_RUN")
            plan = build_plan(as_of=date(2026, 10, 2), runs_root=root / "runs")
            self.assertEqual(plan["summary"]["unavailable_batches"], 68)

    def test_cutoff_submission_not_moderation_and_separate_sources(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.make_run(root, "a", submitted="2026-10-02")
            self.make_run(root, "b", submitted="2026-10-03")
            self.make_run(root, "c", submitted="2026-10-02", network=True)
            plan = build_plan(as_of=date(2026, 10, 2), runs_root=root / "runs")
            self.assertEqual([b["observed_distinct_identities"] for b in plan["batches"][-2:]], [1, 1])
            self.assertEqual(plan["summary"]["cross_run_conflicting_identities"], 1)

    def check_cross_boundary_conflict(self, outside_first):
        for outside_date, reason in (("2023-12-31", "before_start"), ("2026-10-03", "after_cutoff")):
            with self.subTest(outside_date=outside_date), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                dates = (outside_date, "2026-08-01") if outside_first else ("2026-08-01", outside_date)
                self.make_run(root, "a", submitted=dates[0])
                self.make_run(root, "b", submitted=dates[1])
                plan = build_plan(as_of=date(2026, 10, 2), runs_root=root / "runs")
                self.assertEqual(plan["summary"]["cross_run_conflicting_identities"], 1)
                self.assertEqual(plan["summary"]["cross_run_duplicate_observations"], 0)
                august = next(b for b in plan["batches"] if b["batch_id"] == "bv-native-2026-08")
                self.assertEqual(august["observed_distinct_identities"], 1)
                self.assertTrue(all(b["validation_state"] == "HOLD_IDENTITY_CONFLICT" for b in plan["batches"]))
                excluded = plan["summary"]["excluded_out_of_window_observations"]
                self.assertEqual(excluded["total"], 1)
                self.assertEqual(excluded[reason], 1)
                self.assertEqual(sum(r["excluded_out_of_window_observations"]["total"] for r in plan["source_runs"]), 1)

    def test_outside_first_does_not_suppress_in_window_conflict_count(self):
        self.check_cross_boundary_conflict(outside_first=True)

    def test_inside_first_does_not_hide_outside_conflict(self):
        self.check_cross_boundary_conflict(outside_first=False)

    def test_reversed_period_rejected(self):
        with self.assertRaises(ValueError):
            build_plan(as_of=date(2023, 12, 31), runs_root=Path("unused"))


if __name__ == "__main__":
    unittest.main()
