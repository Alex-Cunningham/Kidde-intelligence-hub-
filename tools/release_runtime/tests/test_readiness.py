import copy
import json
from pathlib import Path
import sys
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from readiness import check


class ReadinessTests(unittest.TestCase):
    def setUp(self):
        self.config = json.loads((Path(__file__).resolve().parents[1]/"config/integration.json").read_text())
    def test_current_state_cannot_claim_end_to_end_ready(self):
        result = check(self.config)
        self.assertFalse(result["end_to_end_ready"])
        self.assertTrue(any(b["component"] == "Kidde.com" for b in result["blockers"]))
    def test_no_route_can_be_omitted_from_required_scope(self):
        del self.config["source_routes"]["Target"]
        self.assertIn({"component":"Target","reason":"MISSING_ROUTE"}, check(self.config)["blockers"])
    def test_machine_identity_alone_does_not_clear_source_blocks(self):
        m = self.config["machine_publication"]
        m.update(tenant_id="tenant", application_id="app", workspace_id="group",
                 approved_folder="approved", reporting_service_machine_ingest=True)
        self.assertFalse(check(self.config)["end_to_end_ready"])
    def test_filled_permissions_and_sources_are_not_live_acceptance(self):
        for route in self.config["source_routes"].values():
            route["status"] = "QUALIFIED_WEEKLY_DELTA"
        self.config["machine_publication"].update(tenant_id="tenant", application_id="app",
            workspace_id="group", approved_folder="approved", reporting_service_machine_ingest=True)
        result = check(self.config)
        self.assertFalse(result["end_to_end_ready"])
        self.assertIn({"component": "Publication acceptance", "reason": "FULL_PIPELINE_LIVE_VERIFIED_REQUIRED"}, result["blockers"])
