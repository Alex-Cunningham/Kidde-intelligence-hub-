import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from src.orchestration.weekly import (
    SOURCE_STAGES,
    WeeklyOrchestrationError,
    WeeklyOrchestrator,
    plan_weekly_review_overlap,
)


class WeeklyOrchestrationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        (self.root / "data/manual").mkdir(parents=True)
        self.manifest = self.root / "data/manual/targets.json"
        self.manifest.write_text(json.dumps({"targets": [
            {"item_id": "100", "canonical_product_sku_id": 1},
            {"item_id": "200", "canonical_product_sku_id": 2},
        ]}))
        self.spec = self.root / "spec.json"
        self.spec.write_text(json.dumps({
            "run_id": "2026-W36", "week_of": "2026-08-31", "maximum_freshness_days": 9,
            "sources": [{
                "source_key": "walmart_us", "display_name": "Walmart US",
                "target_manifest": "data/manual/targets.json", "target_id_field": "item_id",
                "capture_root": "/tmp/walmart-weekly", "browser_required": True,
                "limits": {"max_targets": 2, "max_pages_per_target": 2,
                           "max_pages": 4, "max_raw_reviews": 40},
                "commands": {
                    "evidence_import": [".venv/bin/python", "scripts/noop.py"],
                    "review_persistence": [".venv/bin/python", "scripts/ingest_review_evidence.py", "--write-db"],
                },
            }],
        }))
        self.workflow = WeeklyOrchestrator(self.root)
        self.state_path = self.workflow.start(self.spec)

    def tearDown(self) -> None:
        self.temp.cleanup()

    def _json(self, name: str, payload: dict) -> Path:
        path = self.root / name
        path.write_text(json.dumps(payload))
        return path

    def test_start_is_restartable_and_generates_exact_browser_prompt(self) -> None:
        same = self.workflow.start(self.spec)
        self.assertEqual(same, self.state_path)
        state = self.workflow.load(self.state_path)
        source = state["sources"]["walmart_us"]
        self.assertEqual(source["target_ids"], ["100", "200"])
        prompt = Path(source["stages"]["browser_collection"]["artifacts"][0]["path"])
        text = prompt.read_text()
        self.assertIn(source["target_manifest_sha256"], text)
        self.assertIn("Do not bypass controls", text)

    def test_changed_spec_cannot_replace_existing_run(self) -> None:
        payload = json.loads(self.spec.read_text()); payload["week_of"] = "2026-09-01"
        self.spec.write_text(json.dumps(payload))
        with self.assertRaisesRegex(WeeklyOrchestrationError, "different immutable spec"):
            self.workflow.start(self.spec)

    def test_partial_browser_capture_resumes_then_completes(self) -> None:
        partial = self._json("partial.json", {"targets_attempted": 1, "targets_completed": 1,
            "pages_captured": 2, "pages_reused": 0, "raw_review_observations": 20})
        checkpoint1 = self._json("checkpoint1.json", {"completed": ["100"]})
        state = self.workflow.record_browser(self.state_path, "walmart_us", partial, checkpoint1)
        self.assertEqual(state["sources"]["walmart_us"]["stages"]["browser_collection"]["status"], "waiting_human")
        complete = self._json("complete.json", {"targets_attempted": 2, "targets_completed": 2,
            "pages_captured": 4, "pages_reused": 2, "raw_review_observations": 40})
        checkpoint2 = self._json("checkpoint2.json", {"completed": ["100", "200"]})
        state = self.workflow.record_browser(self.state_path, "walmart_us", complete, checkpoint2)
        self.assertEqual(state["sources"]["walmart_us"]["stages"]["browser_collection"]["status"], "completed")
        self.assertEqual(state["sources"]["walmart_us"]["stages"]["evidence_import"]["status"], "ready")

    def test_scope_excess_blocks_only_source(self) -> None:
        report = self._json("scope.json", {"targets_attempted": 3, "targets_completed": 2,
            "pages_captured": 4, "raw_review_observations": 40})
        checkpoint = self._json("checkpoint.json", {})
        state = self.workflow.record_browser(self.state_path, "walmart_us", report, checkpoint)
        self.assertEqual(state["status"], "blocked")
        self.assertEqual(state["exceptions"][0]["classification"], "scope_violation")

    def test_captcha_is_non_retryable(self) -> None:
        report = self._json("captcha.json", {"targets_attempted": 1, "targets_completed": 0,
            "pages_captured": 0, "raw_review_observations": 0, "stop_reason": "CAPTCHA presented"})
        checkpoint = self._json("checkpoint.json", {})
        state = self.workflow.record_browser(self.state_path, "walmart_us", report, checkpoint)
        self.assertFalse(state["exceptions"][0]["retryable"])
        self.assertEqual(state["exceptions"][0]["classification"], "captcha")

    def test_transient_browser_stop_requires_deliberate_checkpoint_resume(self) -> None:
        report = self._json("timeout.json", {"targets_attempted": 1, "targets_completed": 0,
            "pages_captured": 0, "raw_review_observations": 0, "stop_reason": "service timeout"})
        checkpoint = self._json("checkpoint.json", {})
        state = self.workflow.record_browser(self.state_path, "walmart_us", report, checkpoint)
        self.assertTrue(state["exceptions"][0]["retryable"])
        self.assertFalse(state["retry_policy"]["automatic_retries"])
        state = self.workflow.retry_stage(self.state_path, "walmart_us", "browser_collection")
        self.assertEqual(state["sources"]["walmart_us"]["stages"]["browser_collection"]["status"], "waiting_human")
        self.assertIsNotNone(state["exceptions"][0]["resolved_at"])

    def test_stage_dependencies_prevent_skipping_ahead(self) -> None:
        with self.assertRaisesRegex(WeeklyOrchestrationError, "incomplete dependencies"):
            self.workflow.run_stage(self.state_path, "walmart_us", "review_preflight")

    def test_persistence_requires_environment_and_matching_lock(self) -> None:
        state = self.workflow.load(self.state_path)
        source = state["sources"]["walmart_us"]
        for stage in SOURCE_STAGES[:SOURCE_STAGES.index("review_persistence")]:
            source["stages"][stage]["status"] = "completed"
        self.workflow._atomic_json(self.state_path, state)
        lock = self._json("authorization.json", {"approved": True})
        self.workflow.authorize_stage(self.state_path, "walmart_us", "review_persistence", lock)
        with patch.dict(os.environ, {"ALLOW_AZURE_SQL_WRITES": "false"}, clear=False):
            with self.assertRaisesRegex(WeeklyOrchestrationError, "ALLOW_AZURE_SQL_WRITES"):
                self.workflow.run_stage(
                    self.state_path, "walmart_us", "review_persistence",
                    execute=True, authorization_lock=lock,
                )

    def test_power_bi_readiness_requires_all_postflights_and_17_clean_grains(self) -> None:
        state = self.workflow.load(self.state_path)
        for stage in SOURCE_STAGES:
            state["sources"]["walmart_us"]["stages"][stage]["status"] = "completed"
        self.workflow._atomic_json(self.state_path, state)
        grains = {f"view_{index}": 0 for index in range(17)}
        serving = self._json("serving.json", {"v1_validation_passed": True,
            "v2_validation_passed": True, "duplicate_grains": grains})
        state = self.workflow.record_result(self.state_path, None, "serving_validation", serving)
        self.assertEqual(state["global_stages"]["serving_validation"]["status"], "completed")
        readiness = self._json("readiness.json", {"freshness_days": 2, "refresh_inputs_immutable": True})
        state = self.workflow.record_result(self.state_path, None, "power_bi_readiness", readiness)
        self.assertEqual(state["status"], "refresh_ready")

    def test_weekly_overlap_reuses_old_and_merges_new_destination_observations(self) -> None:
        baseline = [{"review_id": 7, "external_review_id": "old-1",
                     "review_fingerprint_sha256": "a" * 64}]
        observations = [
            {"external_review_id": "old-1", "review_fingerprint_sha256": "a" * 64,
             "material_payload_sha256": "m1", "destination_observation": {"item_id": "A"}},
            {"external_review_id": "new-1", "review_fingerprint_sha256": "b" * 64,
             "material_payload_sha256": "m2", "destination_observation": {"item_id": "A"}},
            {"external_review_id": "new-1", "review_fingerprint_sha256": "b" * 64,
             "material_payload_sha256": "m2", "destination_observation": {"item_id": "B"}},
        ]
        plan = plan_weekly_review_overlap(observations, baseline)
        self.assertEqual((plan["create"], plan["reuse_observations"]), (1, 2))
        self.assertEqual(plan["conflicts"], [])
        self.assertEqual(plan["destination_observations_preserved"], 2)

    def test_weekly_overlap_fails_on_same_identity_different_material(self) -> None:
        observations = [
            {"external_review_id": "same", "review_fingerprint_sha256": "a" * 64,
             "material_payload_sha256": "one"},
            {"external_review_id": "same", "review_fingerprint_sha256": "b" * 64,
             "material_payload_sha256": "two"},
        ]
        plan = plan_weekly_review_overlap(observations, [])
        self.assertEqual(len(plan["conflicts"]), 1)


if __name__ == "__main__":
    unittest.main()
