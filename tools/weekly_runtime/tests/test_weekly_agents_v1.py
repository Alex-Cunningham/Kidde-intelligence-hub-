from __future__ import annotations

import json
from dataclasses import replace
import tempfile
import unittest
from pathlib import Path

import yaml

from src.orchestration.weekly import canonical_sha256, sha256_file
from src.processing.weekly_contract import WeeklySourceProcessingContract
from src.weekly_agents.collection import WeeklyCollectionError, _target, collect_source
from src.weekly_agents.configuration import WeeklyConfigurationError, load_weekly_config
from src.weekly_agents.governance import review_source
from src.weekly_agents.model_router import BoundedModelRouter


ROOT = Path(__file__).resolve().parents[1]


class Provider:
    def reason(self, *, model, task, evidence):
        return {"model": model, "task": task, "evidence": evidence}


class WeeklyAgentsV1Tests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)

    def tearDown(self) -> None:
        self.temp.cleanup()

    def _contract(self) -> WeeklySourceProcessingContract:
        original = json.loads((ROOT / "data/weekly_runs/2026-W36-pilot-01/preparation/home_depot_us_targets.json").read_text())
        payload = {"schema_version": "1.0.0", "targets": [original["targets"][0]]}
        payload["content_sha256"] = canonical_sha256(payload)
        manifest = self.root / "targets.json"
        manifest.write_text(json.dumps(payload))
        capture = self.root / "capture"
        output = self.root / "output"
        return WeeklySourceProcessingContract(
            schema_version="1.0.0", run_id="2026-W39-test", source_key="home_depot_us",
            source_name="Home Depot US", batch_key="home_depot_us-2026-W39-test",
            batch_name="fixture", target_manifest_path=str(manifest),
            target_manifest_sha256=sha256_file(manifest),
            target_manifest_content_sha256=payload["content_sha256"], capture_root=str(capture),
            collection_report_path=str(capture / "collection_report.json"),
            checkpoint_path=str(capture / "data/checkpoints/home_depot_us_2026-W39-test.json"),
            raw_evidence_root=str(capture / "data/raw/home_depot_us/2026-W39-test"),
            governed_evidence_root=str(output / "evidence"), governed_batch_path=str(output / "batch.json"),
            transformation_report_path=str(output / "transformation.json"),
            intelligence_output_path=str(output / "intelligence.json"),
            persistence_preflight_path=str(output / "preflight.json"),
            review_authorization_path=str(output / "review_authorization.json"),
            v2_authorization_path=str(output / "v2_authorization.json"),
            power_bi_handoff_path=str(output / "handoff.json"),
            adapter_key="home-depot-us-reviews", parser_version="1.0.0",
            evidence_schema_version="home-depot-weekly-capture-v1",
            synthetic_review_namespace="home_depot_us:synthetic:v1", target_count=1,
            max_pages_per_target=2, max_pages=2, max_raw_reviews=20,
            previous_review_identity_count=0, previous_review_baseline_sha256="0" * 64,
        )

    def test_collection_is_restartable_and_qa_cites_cross_variant_artifact(self) -> None:
        contract = self._contract()
        structured = json.loads((ROOT / "tests/fixtures/home_depot_review_page.json").read_text())
        calls = []

        def fetch(source, target, page):
            calls.append((source, page))
            result = dict(structured)
            result["page_number"] = page
            result["next_page"] = 2 if page == 1 else None
            return f"<html>immutable fixture page {page}</html>".encode(), result

        first = collect_source(contract, fetch)
        second = collect_source(contract, fetch)
        self.assertEqual(len(calls), 2)
        self.assertEqual(first["totals"]["targets_completed"], 1)
        self.assertEqual(second["restart_verification"]["pages_reused_hash_verified"], 2)
        qa = review_source(contract)
        self.assertEqual(qa["disposition"], "NEEDS HUMAN REVIEW")
        self.assertEqual(qa["decision_code"], "NEEDS_HUMAN_REVIEW")
        self.assertNotIn("UNFINISHED_PAGINATION", {row["code"] for row in qa["findings"]})
        cross_variant = next(row for row in qa["findings"] if row["code"] == "CROSS_VARIANT_EVIDENCE")
        self.assertTrue(Path(cross_variant["artifact"]).is_file())

    def test_hash_change_blocks_checkpoint_resume(self) -> None:
        contract = self._contract()
        structured = json.loads((ROOT / "tests/fixtures/home_depot_review_page.json").read_text())
        collect_source(contract, lambda *_: (b"<html>fixture</html>", structured))
        checkpoint = json.loads(contract.checkpoint.read_text())
        raw = Path(checkpoint["listings"]["328175210"]["pages"]["1"]["raw_evidence_path"])
        raw.write_bytes(b"changed")
        with self.assertRaisesRegex(RuntimeError, "missing or changed"):
            collect_source(contract, lambda *_: self.fail("resume must not fetch"))

    def test_model_router_enforces_hard_call_limit(self) -> None:
        router = BoundedModelRouter({"enabled": True, "routine": "luna", "fallback": "terra",
                                     "max_reasoning_calls_per_source": 1}, Provider())
        self.assertEqual(router.reason("walmart_us", "triage", {})["model"], "luna")
        with self.assertRaisesRegex(RuntimeError, "call limit"):
            router.reason("walmart_us", "triage", {})

    def test_configuration_rejects_absolute_manifest(self) -> None:
        config = {"schema_version": "1.0.0", "sources": {"walmart_us": {
            "enabled": True, "target_manifest": "/tmp/targets.json", "max_targets": 1,
            "max_pages_per_target": 1, "max_pages": 1, "max_raw_reviews": 1}},
            "model": {"max_reasoning_calls_per_source": 0}}
        path = self.root / "weekly.yaml"
        path.write_text(yaml.safe_dump(config))
        with self.assertRaisesRegex(WeeklyConfigurationError, "repository-relative"):
            load_weekly_config(path, self.root)

    def test_collector_rejects_unauthorized_retailer_url(self) -> None:
        original = json.loads((ROOT / "data/weekly_runs/2026-W36-pilot-01/preparation/home_depot_us_targets.json").read_text())
        row = dict(original["targets"][0])
        row["product_url"] = f"https://example.com/p/{row['internet_id']}"
        with self.assertRaisesRegex(WeeklyCollectionError, "authorized host"):
            _target("home_depot_us", row)

    def test_workflow_has_least_privilege_artifacts_and_no_write_gate(self) -> None:
        workflow = yaml.safe_load((ROOT / ".github/workflows/weekly-intelligence.yml").read_text())
        self.assertEqual(workflow["permissions"], {"contents": "read", "actions": "read"})
        self.assertNotIn("schedule", workflow[True])  # YAML 1.1 parses the key `on` as true.
        self.assertIn("workflow_dispatch", workflow[True])
        text = (ROOT / ".github/workflows/weekly-intelligence.yml").read_text()
        self.assertIn("if: always()", text)
        self.assertNotIn("ALLOW_AZURE_SQL_WRITES: true", text)
        self.assertNotIn("persist_weekly_v2.py", text)


    def test_access_challenge_pauses_all_remaining_source_targets(self):
        contract = self._contract()
        payload = json.loads(contract.manifest_path.read_text())
        second = dict(payload['targets'][0])
        second['internet_id'] = '328175211'
        second['product_url'] = 'https://www.homedepot.com/p/328175211'
        payload['targets'].append(second)
        payload.pop('content_sha256')
        payload['content_sha256'] = canonical_sha256(payload)
        contract.manifest_path.write_text(json.dumps(payload))
        contract = replace(contract, target_count=2, target_manifest_sha256=sha256_file(contract.manifest_path), target_manifest_content_sha256=payload['content_sha256'])
        calls = []
        def denied(*args):
            calls.append(args)
            raise WeeklyCollectionError('access challenge detected')
        result = collect_source(contract, denied)
        self.assertEqual(len(calls), 1)
        self.assertEqual(result['totals']['targets_blocked'], 2)


    def test_portable_template_is_bound_to_each_run_without_changing_original(self):
        from scripts.run_weekly_intelligence import _build_spec
        from datetime import date
        template = self.root / 'template.json'
        template.write_text(json.dumps({'run_id':'old-run','targets':[]}))
        original = template.read_bytes()
        source = {'target_manifest':str(template),'display_name':'Home Depot US','target_id_field':'internet_id', 'max_targets':1,'max_pages_per_target':1,'max_pages':1,'max_raw_reviews':10}
        spec = _build_spec({},'new-run',date(2026,11,12),self.root/'run',[('home_depot_us',source)])
        bound = json.loads(Path(spec['sources'][0]['target_manifest']).read_text())
        self.assertEqual(bound['run_id'],'new-run')
        self.assertEqual(template.read_bytes(),original)
        digest=bound.pop('content_sha256')
        self.assertEqual(digest,canonical_sha256(bound))

if __name__ == "__main__":
    unittest.main()
