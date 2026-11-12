from __future__ import annotations

import json
import tempfile
import unittest
from unittest.mock import patch
from datetime import date
from pathlib import Path

import yaml

from scripts.run_weekly_intelligence import main
from scripts.build_weekly_run_index import build_index
from src.orchestration.weekly import canonical_sha256
from src.weekly_agents.manifest_refresh import proposal
from src.weekly_agents.model_router import BoundedModelRouter
from src.weekly_agents.notifications import EVENTS, event_payload
from src.weekly_agents.operating import OperatingState, status_for_sources


ROOT = Path(__file__).resolve().parents[1]


class Provider:
    def reason(self, *, model, task, evidence):
        return {"usage": {"total_tokens": 7}, "model": model}


class SupervisedOperatingTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)

    def tearDown(self) -> None:
        self.temp.cleanup()

    def test_state_rejects_skip_and_restarts_with_same_spec(self) -> None:
        path = self.root / "state.json"
        state = OperatingState(path, "week-1", "2026-09-29", "a" * 64)
        with self.assertRaisesRegex(ValueError, "illegal weekly transition"):
            state.advance("QA_COMPLETE")
        state.advance("MANIFESTS_VALIDATED")
        self.assertEqual(OperatingState(path, "week-1", "2026-09-29", "a" * 64).state,
                         "MANIFESTS_VALIDATED")
        with self.assertRaisesRegex(ValueError, "different weekly spec"):
            OperatingState(path, "week-1", "2026-09-29", "b" * 64)

    def test_partial_source_never_becomes_zero_or_pass(self) -> None:
        rows = {"walmart_us": {"status": "EXCEPTION"}, "home_depot_us": {"status": "GO"}}
        self.assertEqual(status_for_sources(rows, allow_partial=True), "PASS_WITH_SOURCE_EXCEPTION")
        self.assertEqual(status_for_sources(rows, allow_partial=False), "BLOCKED")
        self.assertEqual(status_for_sources(rows, allow_partial=True, hard_no_go=True), "BLOCKED")

    def test_model_limits_and_human_escalation(self) -> None:
        router = BoundedModelRouter({"enabled": True, "routine": "luna", "fallback": "terra",
            "escalation": "sol", "max_reasoning_calls_per_source": 2,
            "max_total_calls_per_run": 1, "max_retries": 0}, Provider())
        with self.assertRaisesRegex(RuntimeError, "human invocation"):
            router.reason("walmart_us", "review", {}, escalation=True)
        router.reason("walmart_us", "review", {})
        self.assertEqual(router.summary()["tokens"], 7)
        with self.assertRaisesRegex(RuntimeError, "run model reasoning call limit"):
            router.reason("home_depot_us", "review", {})

    def test_manifest_expansion_is_rejected(self) -> None:
        source = {"source_key": "walmart_us", "limits": {"max_pages_per_target": 2},
                  "targets": [{"item_id": "1"}]}
        candidate = {**source, "targets": [{"item_id": "1"}, {"item_id": "2"}]}
        for name, payload in (("current", source), ("candidate", candidate)):
            payload["content_sha256"] = canonical_sha256(payload)
            (self.root / f"{name}.json").write_text(json.dumps(payload))
        with self.assertRaisesRegex(ValueError, "new-target discovery"):
            proposal(self.root / "current.json", self.root / "candidate.json", max_pages_per_target=2)

    def test_supervised_offline_run_keeps_approval_closed(self) -> None:
        run_root = self.root / "run"
        code = main(["--mode", "weekly_delta_supervised", "--run-id", "2026-W40-offline-test",
                     "--week-of", date(2026, 9, 29).isoformat(), "--run-root", str(run_root),
                     "--source", "walmart_us", "--no-collect"])
        self.assertEqual(code, 3)
        report = json.loads((run_root / "weekly_run_report.json").read_text())
        handoff = json.loads((run_root / "approval_handoff.json").read_text())
        history = json.loads((run_root / "run_history.json").read_text())
        self.assertEqual(report["status"], "BLOCKED")
        self.assertIsNone(report["sources"]["walmart_us"]["raw_review_observations"])
        self.assertFalse(handoff["approved"])
        self.assertFalse(handoff["production_write_executed"])
        self.assertEqual(history["persistence_status"], "NOT_EXECUTED")
        self.assertEqual(history["state"], "BLOCKED")
        archive = self.root / "archive"
        archive.mkdir()
        (archive / "run").symlink_to(run_root, target_is_directory=True)
        index = build_index(archive)
        self.assertEqual(index["runs"][0]["run_id"], "2026-W40-offline-test")
        self.assertEqual(len(index["runs"][0]["history_sha256"]), 64)

    def test_events_and_disabled_schedule(self) -> None:
        self.assertEqual(len(EVENTS), 7)
        self.assertEqual(event_payload("SOURCE_BLOCKED", "r", status="RED")["event"], "SOURCE_BLOCKED")
        workflow = yaml.safe_load((ROOT / ".github/workflows/weekly-intelligence.yml").read_text())
        self.assertNotIn("schedule", workflow[True])
        self.assertIn("weekly_delta_supervised", workflow[True]["workflow_dispatch"]["inputs"]["mode"]["options"])
        config = yaml.safe_load((ROOT / "config/weekly.yaml").read_text())
        self.assertFalse(config["schedule"]["enabled"])
        self.assertFalse(config["agent_reach"]["enabled"])


    def test_cloud_access_hold_prevents_network_calls(self):
        run_root = self.root / 'held-run'
        with patch.dict('os.environ', {'KIDDE_RUNNER_CLASS':'github_hosted'}):
            code = main(['--run-id','held-test','--run-root',str(run_root),'--source','walmart_us'],fetcher=lambda *_: self.fail('Held source must not make network requests'))
        self.assertEqual(code,3)
        report=json.loads((run_root/'weekly_run_report.json').read_text())
        self.assertIn('walmart_us',report['source_access_holds'])
        self.assertTrue(any(x.get('detail')=='SourceAccessHold' for x in report['exceptions']))

if __name__ == "__main__":
    unittest.main()
