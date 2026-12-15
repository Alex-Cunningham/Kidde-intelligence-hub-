import copy
import json
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import run
from control import ControlError, Escrow, digest


class Store:
    def __init__(self, config):
        self.value = {"schema_version": 1, "allocation_sha256": digest(config),
                      "attempts": {}, "account_holds": {}, "route_holds": {}}
        self.commits = []

    def read(self):
        return copy.deepcopy(self.value)

    def commit(self, value):
        self.commits.append(copy.deepcopy(value))
        self.value = copy.deepcopy(value)


class ControlDiagnosticsTests(unittest.TestCase):
    def setUp(self):
        self.config = json.loads((run.ROOT / "config/allocation.json").read_text())
        self.targets = json.loads((run.ROOT / "config/targets.json").read_text())
        self.store = Store(self.config)
        self.active = datetime(2026, 11, 12, tzinfo=timezone.utc)
        self.expired = datetime(2026, 12, 15, tzinfo=timezone.utc)

    def escrow(self, date):
        return Escrow(self.store, self.config, now=lambda: date)

    def test_available_check_does_not_reserve_or_commit(self):
        escrow = self.escrow(self.active)
        result = escrow.check_available("apish", "apish_lowes", 1)
        self.assertEqual(result["remaining_units"], 40)
        self.assertEqual(self.store.commits, [])
        self.assertEqual(escrow.state["attempts"], {})

    def test_expired_preflight_never_constructs_client_or_creates_inflight_session(self):
        client = Mock()
        route = list(run.ROUTES["apish_lowes"])
        route[5] = client
        with tempfile.TemporaryDirectory() as folder, patch.dict(run.ROUTES, {"apish_lowes": tuple(route)}), patch.object(run, "paid_collection_paused", return_value=False):
            output = Path(folder) / "provider-session"
            with self.assertRaisesRegex(ControlError, "PREPAID_ALLOCATION_EXPIRED"):
                run.capture(self.targets[0], self.escrow(self.expired), output, "no-dispatch")
            client.assert_not_called()
            self.assertFalse(output.exists())
        self.assertEqual(self.store.commits, [])

    def test_existing_holds_and_unknown_outcomes_survive_preflight(self):
        self.store.value["account_holds"]["apish"] = "PROVIDER_ACCESS_OR_TRANSPORT_FAILURE"
        escrow = self.escrow(self.active)
        original = copy.deepcopy(escrow.state)
        with self.assertRaisesRegex(ControlError, "PERSISTED_SOURCE_HOLD"):
            escrow.check_available("apish", "apish_lowes", 1)
        self.assertEqual(original, escrow.state)
        self.assertEqual(self.store.commits, [])

    def test_only_allowlisted_exception_codes_are_reported(self):
        result = run.control_failure("apish_lowes", ControlError("credential=do-not-publish"))
        self.assertEqual(result["reason"], "UNCLASSIFIED_CONTROL_FAILURE")
        self.assertNotIn("do-not-publish", json.dumps(result))
        result = run.control_failure("apish_lowes", ControlError("PREPAID_ALLOCATION_EXPIRED"))
        self.assertEqual(result["reason"], "PREPAID_ALLOCATION_EXPIRED")

    def test_control_check_publishes_expiry_without_provider_calls_or_state_writes(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "config").mkdir()
            (root / "config/targets.json").write_text(json.dumps(self.targets))
            (root / "config/allocation.json").write_text(json.dumps(self.config))
            (root / "config/execution-policy.json").write_text(json.dumps({"schema_version":1,"paid_collection_paused":False}))
            expired = self.escrow(self.expired)
            with patch.object(run, "ROOT", root), patch.object(run, "GitHubState"), \
                    patch.object(run, "Escrow", return_value=expired), patch.object(run, "capture") as capture:
                status = run.main(["--run-id", "controls-only", "--check-controls"])
            result = json.loads((root / "artifacts/controls-only/provider_run_report.json").read_text())
            capture.assert_not_called()
            self.assertEqual(status, 3)
            self.assertEqual(result["status"], "CONTROLS_BLOCKED")
            self.assertEqual(result["mode"], "control_check")
            self.assertEqual(result["sources"][0]["reason"], "PREPAID_ALLOCATION_EXPIRED")
            self.assertEqual(self.store.commits, [])
            self.assertFalse(result["production_sql_modified"])
            self.assertFalse(result["power_bi_modified"])

    def test_remote_control_failure_is_not_reported_as_successful_validation(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "config").mkdir()
            (root / "config/targets.json").write_text(json.dumps(self.targets))
            (root / "config/allocation.json").write_text(json.dumps(self.config))
            (root / "config/execution-policy.json").write_text(json.dumps({"schema_version":1,"paid_collection_paused":False}))
            with patch.object(run, "ROOT", root), patch.object(run, "GitHubState"), \
                    patch.object(run, "Escrow", side_effect=ControlError("ESCROW_ALLOCATION_CHANGED")):
                status = run.main(["--run-id", "bad-control", "--check-controls"])
            result = json.loads((root / "artifacts/bad-control/provider_run_report.json").read_text())
            self.assertEqual(status, 3)
            self.assertEqual(result["status"], "CONTROLS_BLOCKED")
            self.assertEqual(result["sources"][0]["reason"], "ESCROW_ALLOCATION_CHANGED")

    def test_explicit_paid_pause_stops_before_control_or_client_dispatch(self):
        escrow = Mock()
        with patch.object(run, "paid_collection_paused", return_value=True):
            with self.assertRaisesRegex(ControlError, "PAID_COLLECTION_PAUSED_BY_USER"):
                run.capture(self.targets[0], escrow, Path("unused"), "paused")
        escrow.check_available.assert_not_called()
        escrow.reserve.assert_not_called()

    def test_missing_execution_policy_denies_collection(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(run, "ROOT", Path(folder)):
            with self.assertRaisesRegex(ControlError, "EXECUTION_POLICY_UNVERIFIED"):
                run.require_paid_authorization()


if __name__ == "__main__":
    unittest.main()
