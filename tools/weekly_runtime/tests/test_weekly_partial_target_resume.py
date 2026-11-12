from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

import yaml

from scripts.weekly_orchestrator import parser
from src.orchestration.weekly import WeeklyOrchestrationError, WeeklyOrchestrator, canonical_sha256, sha256_file
from src.processing.weekly_source import load_contract
from src.weekly_agents.collection import _capture_page, _report_row, _target
from src.weekly_agents.governance import review_source
from src.weekly_agents.operating import atomic_json
from src.weekly_agents.partial_resume import _progress, bundle_digest, prepare_bundle, record_target, target_request


ROOT = Path(__file__).resolve().parents[1]


class PartialTargetResumeTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        original = json.loads((ROOT / "data/weekly_runs/2026-W36-pilot-01/preparation/home_depot_us_targets.json").read_text())
        self.rows = original["targets"]
        manifest = {"schema_version": "1.0.0", "run_id": "run-1", "source_key": "home_depot_us",
                    "targets": self.rows}
        manifest["content_sha256"] = canonical_sha256(manifest)
        self.manifest_path = self.root / "targets.json"
        atomic_json(self.manifest_path, manifest)
        self.run_root = self.root / "run"
        spec = {"run_id": "run-1", "week_of": "2026-09-29", "sources": [{
            "source_key": "home_depot_us", "display_name": "Home Depot US",
            "target_manifest": str(self.manifest_path), "target_id_field": "internet_id",
            "capture_root": str(self.run_root / "capture"),
            "limits": {"max_targets": 5, "max_pages_per_target": 2,
                       "max_pages": 10, "max_raw_reviews": 100}}]}
        spec_path = self.root / "spec.json"
        atomic_json(spec_path, spec)
        self.workflow = WeeklyOrchestrator(self.root)
        self.state_path = self.workflow.start(spec_path, self.run_root)
        state = self.workflow.bind_processors(self.state_path)
        self.contract = load_contract(Path(state["sources"]["home_depot_us"]["processing_contract"]["path"]))

    def tearDown(self) -> None:
        self.temp.cleanup()

    def _bundle(self, index: int, *, unmapped_variant: bool = False,
                duplicate_prior_id: bool = False) -> Path:
        row = self.rows[index]
        target_id = str(row["internet_id"])
        target = _target("home_depot_us", row)
        structured = json.loads((ROOT / "tests/fixtures/home_depot_review_page.json").read_text())
        structured["internet_id"] = target_id
        structured["source_url"] = row["product_url"]
        structured["next_page"] = None
        structured["total_pages"] = 1
        structured["listing"]["canonical_url"] = row["product_url"]
        structured["listing"]["model_number"] = row["manufacturer_model"]
        for review_index, review in enumerate(structured["reviews"]):
            review["native_review_id"] = f"{target_id}-{review_index}"
            review["body"] = f"{review['body']} Listing {target_id}."
            review["reviewed_model"] = row["manufacturer_model"]
            review["reviewed_internet_id"] = target_id
            review["reviewed_pack_quantity"] = 1
            review["reviewed_product_name"] = f"Kidde {row['manufacturer_model']} single unit"
        if duplicate_prior_id:
            structured["reviews"][0]["native_review_id"] = f"{self.rows[0]['internet_id']}-0"
        if index == 0:
            structured["reviews"][1]["reviewed_internet_id"] = "999999999"
            structured["reviews"][1]["reviewed_pack_quantity"] = 4
            structured["reviews"][1]["reviewed_product_name"] = "Kidde 20SAR 4-pack"
            structured["reviews"][1]["body"] = "This review identifies the 4-pack variant."
        if unmapped_variant:
            structured["reviews"][0]["body"] = "This is explicitly for a 4-pack."
            structured["reviews"][0]["reviewed_pack_quantity"] = None
        page = _capture_page(self.contract, target, row, target_id, 1,
                             lambda *_: (f"<html>{target_id}</html>".encode(), structured), 0)
        submission = Path(self.contract.capture_root) / "submissions" / target_id
        report_path = submission / "collection_report.json"
        checkpoint_path = submission / "checkpoint.json"
        evidence = _report_row(page, "home_depot_us", target)
        report = {"schema_version": "1.0.0", "run_id": "run-1", "source_key": "home_depot_us",
            "batch_key": self.contract.batch_key, "evidence_schema_version": self.contract.evidence_schema_version,
            "manifest_hashes": {"expected_file_sha256": self.contract.target_manifest_sha256,
                "observed_file_sha256": self.contract.target_manifest_sha256,
                "expected_content_sha256": self.contract.target_manifest_content_sha256,
                "observed_content_sha256": self.contract.target_manifest_content_sha256},
            "totals": {"targets_attempted": 1, "targets_completed": 1, "targets_blocked": 0,
                "targets_skipped": 0, "pages_captured": 1, "raw_review_observations": page["raw_review_count"],
                "active_evidence_file_count": 2, "total_immutable_evidence_file_count": 2},
            "evidence_files": [evidence], "audit_only_evidence": [],
            "pagination_stops": [{"target_id": target_id, "continuation": None, "stop_reason": "source_end"}],
            "restart_verification": {"validation_passed": True, "pages_reused_hash_verified": 0,
                                     "duplicate_refetches": 0}}
        checkpoint = {"schema_version": "1.0.0", "run_id": "run-1",
            "source_key": "home_depot_us", "batch_key": self.contract.batch_key,
            "manifest_file_sha256": self.contract.target_manifest_sha256,
            "manifest_content_sha256": self.contract.target_manifest_content_sha256,
            "listings": {target_id: {"status": "succeeded", "pages": {"1": page}}}}
        atomic_json(report_path, report)
        atomic_json(checkpoint_path, checkpoint)
        bundle_path = submission / "bundle.json"
        return prepare_bundle(self.workflow, self.state_path, "home_depot_us", target_id,
                              report_path, checkpoint_path, bundle_path)

    def _record(self, index: int, bundle_path: Path | None = None) -> dict:
        return record_target(self.workflow, self.state_path, "run-1", "home_depot_us",
                             str(self.rows[index]["internet_id"]), bundle_path or self._bundle(index))

    def test_one_target_then_second_then_full_source(self) -> None:
        first_bundle = self._bundle(0)
        state = self._record(0, first_bundle)
        source = state["sources"]["home_depot_us"]
        progress = source["partial_resume"]
        self.assertEqual(progress["source_progress"]["completed_targets"], 1)
        self.assertEqual(progress["source_progress"]["outstanding_targets"], 4)
        self.assertEqual(progress["status"], "SOURCE_PARTIALLY_COMPLETE")
        self.assertEqual(source["stages"]["browser_collection"]["status"], "waiting_human")
        self.assertEqual(source["stages"]["evidence_import"]["status"], "pending")
        self.assertEqual(source["metrics"]["targets_outstanding"], 4)
        self.assertEqual(progress["targets"][str(self.rows[0]["internet_id"])]["variant_exceptions"][0]["mapping"],
                         "rejected_cross_variant")
        self.assertFalse(progress["source_progress"]["approved"])
        self.assertEqual(self._record(0, first_bundle)["sources"]["home_depot_us"]["partial_resume"], progress)
        self.assertEqual(len(progress["history"]), 3)
        self.assertEqual(source["metrics"]["raw_reviews"], 2)
        state = self._record(1)
        self.assertEqual(state["sources"]["home_depot_us"]["partial_resume"]["source_progress"]["completed_targets"], 2)
        for index in (2, 3, 4):
            state = self._record(index)
        source = state["sources"]["home_depot_us"]
        self.assertEqual(source["partial_resume"]["status"], "SOURCE_COMPLETE")
        self.assertEqual(source["stages"]["browser_collection"]["status"], "completed")
        self.assertEqual(source["partial_resume"]["source_progress"]["outstanding_targets"], 0)
        self.assertEqual(review_source(self.contract, governed_variant_rejection=True)["decision_code"], "GO")
        self.assertEqual(self._record(0, first_bundle)["sources"]["home_depot_us"]["partial_resume"]["status"],
                         "SOURCE_COMPLETE")

    def test_rejects_wrong_target_hash_extra_target_and_tampering(self) -> None:
        bundle_path = self._bundle(0)
        bundle = json.loads(bundle_path.read_text())
        bundle["target_row_sha256"] = "0" * 64
        atomic_json(bundle_path, bundle)
        with self.assertRaisesRegex(WeeklyOrchestrationError, "target_row_sha256"):
            self._record(0, bundle_path)
        bundle["target_row_sha256"] = target_request(self.workflow, self.state_path,
                                                     "home_depot_us", str(self.rows[0]["internet_id"]))["target_row_sha256"]
        atomic_json(bundle_path, bundle)
        with self.assertRaisesRegex(WeeklyOrchestrationError, "not in the locked"):
            target_request(self.workflow, self.state_path, "home_depot_us", "999999999")
        report_path = bundle_path.parent / "collection_report.json"
        report = json.loads(report_path.read_text())
        extra = dict(report["evidence_files"][0]); extra["internet_id"] = "999999999"
        report["evidence_files"].append(extra)
        atomic_json(report_path, report)
        with self.assertRaisesRegex(WeeklyOrchestrationError, "one complete authorized target"):
            self._record(0, bundle_path)
        report["evidence_files"].pop()
        atomic_json(report_path, report)
        raw = Path(report["evidence_files"][0]["raw_evidence_path"])
        raw.write_bytes(b"tampered")
        with self.assertRaisesRegex(WeeklyOrchestrationError, "evidence missing or changed"):
            self._record(0, bundle_path)

    def test_illegal_progress_transition(self) -> None:
        with self.assertRaisesRegex(WeeklyOrchestrationError, "illegal partial target transition"):
            _progress({"status": "SOURCE_COMPLETE", "history": []}, "PARTIAL_EVIDENCE_RECEIVED", "x")

    def test_workflow_target_inputs_and_closed_schedule(self) -> None:
        args = parser().parse_args(["record-browser", "--state", str(self.state_path),
            "--source", "home_depot_us", "--resume-scope", "target", "--run-id", "run-1",
            "--target-id", "328175210", "--evidence-artifact", "bundle.json"])
        self.assertEqual(args.resume_scope, "target")
        self.assertEqual(args.target_id, "328175210")
        config = yaml.safe_load((ROOT / "config/weekly.yaml").read_text())
        self.assertFalse(config["schedule"]["enabled"])
        self.assertFalse(config["agent_reach"]["enabled"])

    def test_wrong_run_source_and_traversal_are_rejected(self) -> None:
        bundle_path = self._bundle(0)
        with self.assertRaisesRegex(WeeklyOrchestrationError, "run ID"):
            record_target(self.workflow, self.state_path, "wrong-run", "home_depot_us",
                          str(self.rows[0]["internet_id"]), bundle_path)
        bundle = json.loads(bundle_path.read_text())
        bundle["source_key"] = "walmart_us"
        atomic_json(bundle_path, bundle)
        with self.assertRaisesRegex(WeeklyOrchestrationError, "source_key"):
            self._record(0, bundle_path)
        bundle["source_key"] = "home_depot_us"
        bundle["report_path"] = "../outside.json"
        atomic_json(bundle_path, bundle)
        with self.assertRaisesRegex(WeeklyOrchestrationError, "without traversal"):
            self._record(0, bundle_path)

    def test_accepted_target_rejects_divergent_bundle_and_missing_reviewed_pack(self) -> None:
        bundle_path = self._bundle(0)
        self._record(0, bundle_path)
        bundle = json.loads(bundle_path.read_text())
        bundle["approved"] = True
        atomic_json(bundle_path, bundle)
        with self.assertRaisesRegex(WeeklyOrchestrationError, "cannot be replaced"):
            self._record(0, bundle_path)
        fresh = self._bundle(1)
        report = json.loads((fresh.parent / "collection_report.json").read_text())
        structured_path = Path(report["evidence_files"][0]["structured_evidence_path"])
        structured = json.loads(structured_path.read_text())
        structured["reviews"][0]["body"] = "This is explicitly for a 4-pack."
        structured["reviews"][0]["reviewed_pack_quantity"] = None
        # Evidence is immutable: editing it is caught before reviewed-variant QA.
        structured_path.write_text(json.dumps(structured))
        with self.assertRaisesRegex(WeeklyOrchestrationError, "evidence missing or changed"):
            self._record(1, fresh)

    def test_unmapped_pack_disclosure_does_not_complete_target(self) -> None:
        bundle_path = self._bundle(1, unmapped_variant=True)
        state = self._record(1, bundle_path)
        progress = state["sources"]["home_depot_us"]["partial_resume"]
        self.assertEqual(progress["source_progress"]["completed_targets"], 0)
        self.assertEqual(progress["targets"][str(self.rows[1]["internet_id"])]["qa_status"], "NO_GO")
        qa = json.loads(Path(progress["targets"][str(self.rows[1]["internet_id"])]["qa_artifact"]).read_text())
        self.assertIn("REVIEWED_VARIANT_DISCLOSURE_UNMAPPED", {row["code"] for row in qa["findings"]})

    def test_cross_target_duplicate_id_blocks_second_target(self) -> None:
        self._record(0)
        second = self._bundle(1, duplicate_prior_id=True)
        state = self._record(1, second)
        progress = state["sources"]["home_depot_us"]["partial_resume"]
        self.assertEqual(progress["source_progress"]["completed_targets"], 1)
        self.assertEqual(progress["targets"][str(self.rows[1]["internet_id"])]["qa_status"], "NO_GO")
        qa = json.loads(Path(progress["targets"][str(self.rows[1]["internet_id"])]["qa_artifact"]).read_text())
        self.assertIn("DUPLICATE_ID_CONFLICT", {row["code"] for row in qa["findings"]})

    def test_checkpoint_extra_target_rejected_even_with_fresh_bundle_hash(self) -> None:
        bundle_path = self._bundle(0)
        checkpoint_path = bundle_path.parent / "checkpoint.json"
        checkpoint = json.loads(checkpoint_path.read_text())
        checkpoint["listings"]["999999999"] = {"status": "succeeded", "pages": {}}
        atomic_json(checkpoint_path, checkpoint)
        bundle = json.loads(bundle_path.read_text())
        bundle["evidence_bundle_sha256"] = bundle_digest(self.workflow, self.state_path,
            "home_depot_us", bundle_path.parent / "collection_report.json", checkpoint_path)
        atomic_json(bundle_path, bundle)
        with self.assertRaisesRegex(WeeklyOrchestrationError, "extra target"):
            self._record(0, bundle_path)

    def test_prior_accepted_evidence_change_blocks_next_target(self) -> None:
        first = self._bundle(0)
        self._record(0, first)
        first_report = json.loads((first.parent / "collection_report.json").read_text())
        Path(first_report["evidence_files"][0]["raw_evidence_path"]).write_bytes(b"changed")
        second = self._bundle(1)
        with self.assertRaisesRegex(WeeklyOrchestrationError, "evidence missing or changed"):
            self._record(1, second)


if __name__ == "__main__":
    unittest.main()
