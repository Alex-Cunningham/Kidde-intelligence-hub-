from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from scripts.validate_weekly_processor_binding import OUTPUT, main as validate_binding
from src.orchestration.weekly import WeeklyOrchestrator, canonical_sha256, sha256_file


class WeeklyProcessorBindingTests(unittest.TestCase):
    def test_real_adapters_process_three_synthetic_work_handoffs_restartably(self) -> None:
        self.assertEqual(validate_binding(), 0)
        report = json.loads(OUTPUT.read_text())
        self.assertTrue(report["validation_passed"])
        self.assertEqual(set(report["sources"]), {"walmart_us", "home_depot_us", "lowes_us"})
        self.assertTrue(all(row["output_hashes_stable_on_restart"] for row in report["sources"].values()))
        self.assertTrue(all(row["conflicts"] == 0 for row in report["sources"].values()))

    def test_processor_contract_and_review_approval_are_run_specific(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory); manifest = root / "targets.json"
            payload = {"schema_version": "weekly-target-manifest-v1", "targets": [{
                "item_id": "100", "canonical_product_sku_id": 1,
                "resume": {"known_review_count": 2, "baseline_sha256": "a" * 64},
            }]}
            payload["content_sha256"] = canonical_sha256(payload)
            manifest.write_text(json.dumps(payload))
            spec = root / "spec.json"
            spec.write_text(json.dumps({"run_id": "run-1", "week_of": "2026-09-01", "sources": [{
                "source_key": "walmart_us", "display_name": "Walmart US",
                "target_manifest": str(manifest), "target_id_field": "item_id",
                "capture_root": str(root / "capture"), "limits": {"max_targets": 1,
                    "max_pages_per_target": 2, "max_pages": 2, "max_raw_reviews": 20},
            }]}))
            workflow = WeeklyOrchestrator(root); state_path = workflow.start(spec, root / "run")
            state = workflow.bind_processors(state_path)
            source = state["sources"]["walmart_us"]
            contract_path = Path(source["processing_contract"]["path"])
            contract = json.loads(contract_path.read_text())
            self.assertEqual(contract["source_name"], "Walmart")
            self.assertEqual(contract["batch_key"], "walmart_us-run-1")
            self.assertEqual(contract["previous_review_identity_count"], 2)
            self.assertEqual(source["processing_contract"]["sha256"], sha256_file(contract_path))
            prompt = Path(source["stages"]["browser_collection"]["artifacts"][0]["path"]).read_text()
            self.assertIn(contract["contract_sha256"], prompt)

            batch_path = Path(contract["governed_batch_path"]); batch_path.parent.mkdir(parents=True)
            batch_path.write_text(json.dumps({"metadata": {"batch_content_sha256": "b" * 64}}))
            state = workflow.load(state_path); source = state["sources"]["walmart_us"]
            for stage in ("browser_collection", "evidence_import", "review_transformation", "identity_resolution"):
                source["stages"][stage]["status"] = "completed"
            workflow._atomic_json(state_path, state)
            preflight = root / "preflight.json"
            preflight.write_text(json.dumps({"validation_passed": True, "creates": 3,
                "reuses": 4, "conflicts": 0, "eligible_reviews": 2,
                "batch_content_sha256": "b" * 64}))
            final = workflow.register_review_preflight(state_path, "walmart_us", preflight)
            self.assertEqual(final["sources"]["walmart_us"]["stages"]["review_persistence"]["status"],
                             "waiting_approval")
            lock = json.loads(Path(final["sources"]["walmart_us"]["review_authorization"]["path"]).read_text())
            self.assertFalse(lock["approved"])
            self.assertEqual(lock["allowed_scope"]["creates"], 3)
            self.assertIn("--write-db", lock["exact_command"])


if __name__ == "__main__":
    unittest.main()
