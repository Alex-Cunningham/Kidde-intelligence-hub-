from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

import yaml
from bs4 import BeautifulSoup

from src.collectors.walmart_reviews import WalmartReviewAdapterError
from src.weekly_agents.routing import RunnerRoutingError, build_smoke_matrix, load_routing
from src.weekly_agents.smoke import (
    AccessRestricted,
    SmokeCapture,
    SmokeDiagnosticError,
    _failure_class,
    compare_appended_rows,
    detect_access_restriction,
    load_smoke_manifest,
    review_fingerprint,
    run_source_smoke,
    sanitize_dom,
    walmart_challenge_evidence,
)


ROOT = Path(__file__).resolve().parents[1]
SMOKE = ROOT / "data/manifests/weekly_smoke/2026-W39"


def row(identity: str | None, *, body: str, date: str = "September 5, 2026") -> dict:
    return {"native_review_id": identity, "review_date": date, "rating": "5",
            "title": "Governed smoke fixture", "body": body,
            "reviewer_display_name": "Fixture Reviewer", "reviewed_product_name": None,
            "reviewed_model": None}


class WeeklySourceSmokeTests(unittest.TestCase):
    def test_all_manifests_are_hash_bound_to_one_governed_target(self) -> None:
        expected = {"walmart_us": "10099167", "home_depot_us": "328175220",
                    "lowes_us": "5019242371"}
        for source, target_id in expected.items():
            manifest, target = load_smoke_manifest(SMOKE / f"{source}.json", ROOT)
            self.assertEqual(manifest["target_id"], target_id)
            self.assertEqual(str(target[manifest["target_id_field"]]), target_id)
            self.assertEqual(manifest["maximum_transient_retries"], 1)

    def test_happy_path_writes_all_artifacts_with_zero_ai_and_no_write(self) -> None:
        cases = {
            "walmart_us": (row("W1", body="first Walmart review"), row("W2", body="second Walmart review")),
            "home_depot_us": (row("HD1", body="first Home Depot review"), row("HD2", body="second Home Depot review")),
            "lowes_us": (row(None, body="first Lowe's review"), row(None, body="second Lowe's review")),
        }
        with tempfile.TemporaryDirectory() as directory:
            for source, (before, after) in cases.items():
                manifest = json.loads((SMOKE / f"{source}.json").read_text())
                output = Path(directory) / source

                def capture(_manifest, _target, before=before, after=after, manifest=manifest):
                    return SmokeCapture(
                        identity={"target_id": manifest["target_id"], "brand": manifest["expected_brand"],
                                  "model": manifest["expected_model"],
                                  "pack_quantity": manifest["expected_pack_quantity"]},
                        before_rows=[before], after_rows=[after], before_raw=b"before",
                        after_raw=b"after", continuation=manifest["continuation_contract"],
                        limitations=[],
                    )

                result = run_source_smoke(SMOKE / f"{source}.json", output, ROOT, capture)
                self.assertEqual(result["color"], "GREEN")
                self.assertEqual(result["metrics"]["ai_calls"], 0)
                self.assertFalse(result["production_write_executed"])
                for name in ("collection_report.json", "checkpoint.json", "qa_report.json", "smoke_result.json"):
                    self.assertTrue((output / name).is_file())
                self.assertEqual(len(list((output / "raw_evidence").glob("*"))), 2)

    def test_click_compare_requires_genuinely_new_fingerprint(self) -> None:
        first = row(None, body="same review")
        duplicate = dict(first)
        self.assertEqual(compare_appended_rows([first], [duplicate]), [])
        self.assertNotEqual(review_fingerprint(first), review_fingerprint(row(None, body="new review")))

    def test_no_new_lowes_row_is_red_and_artifacts_survive(self) -> None:
        manifest = json.loads((SMOKE / "lowes_us.json").read_text())
        same = row(None, body="unchanged Lowe's review")
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory)
            result = run_source_smoke(
                SMOKE / "lowes_us.json", output, ROOT,
                lambda *_: SmokeCapture(
                    identity={"target_id": manifest["target_id"], "brand": manifest["expected_brand"],
                              "model": manifest["expected_model"], "pack_quantity": 1},
                    before_rows=[same], after_rows=[same], before_raw=b"before", after_raw=b"after",
                    continuation="show_10_more_click_compare", limitations=[]),
            )
            self.assertEqual(result["color"], "RED")
            self.assertIn("no genuinely new", result["reason"])
            self.assertTrue((output / "qa_report.json").is_file())

    def test_access_challenges_fail_closed(self) -> None:
        for status, text in ((403, "normal"), (200, "Verify you are human"), (429, "normal")):
            with self.assertRaises(AccessRestricted):
                detect_access_restriction(status=status, text=text)

    def test_walmart_incidental_captcha_configuration_is_not_a_challenge(self) -> None:
        fixture = (ROOT / "tests/fixtures/walmart_smoke_incidental_captcha.html").read_text()
        soup = BeautifulSoup(fixture, "html.parser")
        evidence = walmart_challenge_evidence(
            status=200, final_url="https://www.walmart.com/reviews/product/10099167",
            title=soup.title.get_text(), visible_text=soup.main.get_text(" "),
            visible_selectors={"px_captcha": False},
            has_next_data=soup.select_one("script#__NEXT_DATA__") is not None,
        )
        self.assertIn("enableDifferentCaptchaMethod=false", fixture)
        self.assertFalse(evidence["is_challenge"])

    def test_walmart_rendered_challenge_is_access_control(self) -> None:
        fixture = (ROOT / "tests/fixtures/walmart_smoke_actual_challenge.html").read_text()
        soup = BeautifulSoup(fixture, "html.parser")
        evidence = walmart_challenge_evidence(
            status=200, final_url="https://www.walmart.com/blocked",
            title=soup.title.get_text(), visible_text=soup.body.get_text(" "),
            visible_selectors={"px_captcha": soup.select_one("#px-captcha") is not None},
            has_next_data=False,
        )
        self.assertTrue(evidence["is_challenge"])
        self.assertIn("visible_challenge_container", evidence["reasons"])

    def test_walmart_missing_payload_is_parser_drift_not_captcha(self) -> None:
        fixture = (ROOT / "tests/fixtures/walmart_smoke_missing_payload.html").read_text()
        soup = BeautifulSoup(fixture, "html.parser")
        evidence = walmart_challenge_evidence(
            status=200, final_url="https://www.walmart.com/reviews/product/10099167",
            title=soup.title.get_text(), visible_text=soup.body.get_text(" "),
            visible_selectors={"px_captcha": False}, has_next_data=False,
        )
        self.assertFalse(evidence["is_challenge"])
        self.assertEqual(_failure_class(WalmartReviewAdapterError("missing __NEXT_DATA__")), "parser_drift")

    def test_failure_diagnostics_are_sanitized_and_retained(self) -> None:
        error = SmokeDiagnosticError(
            "missing __NEXT_DATA__", failure_class="parser_drift",
            diagnostics={"failure_class": "parser_drift", "final_url": "https://example.test/path"},
            sanitized_dom=sanitize_dom('<html><script>access_token=secret</script><input value="password"><body>safe</body></html>').encode(),
            screenshot=b"png", retryable=False,
        )
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory)
            result = run_source_smoke(SMOKE / "walmart_us.json", output, ROOT,
                                      lambda *_: (_ for _ in ()).throw(error))
            self.assertEqual(result["metrics"]["failure_class"], "parser_drift")
            self.assertTrue((output / "failure_diagnostics.json").is_file())
            evidence_names = {Path(row["path"]).suffix for row in result["evidence"]}
            self.assertTrue({".html", ".png", ".json"}.issubset(evidence_names))
            dom = next((output / "raw_evidence").glob("sanitized-final-dom-*.html")).read_text()
            self.assertNotIn("access_token", dom)
            self.assertNotIn("password", dom)

    def test_runner_class_routing_and_unsupported_class_fail_closed(self) -> None:
        config = load_routing(ROOT / "config/weekly_smoke.yaml")
        matrix = build_smoke_matrix(config)
        by_source = {row["source"]: row for row in matrix["include"]}
        self.assertEqual(by_source["walmart_us"]["runs_on"], ["ubuntu-latest"])
        self.assertEqual(by_source["home_depot_us"]["runs_on"], ["self-hosted", "kidde-browser"])
        self.assertEqual(by_source["lowes_us"]["runs_on"], ["self-hosted", "kidde-browser"])
        walmart = build_smoke_matrix(config, source="walmart_us", runner_class="github_hosted")
        self.assertEqual([row["source"] for row in walmart["include"]], ["walmart_us"])
        with self.assertRaises(RunnerRoutingError):
            build_smoke_matrix(config, runner_class="unapproved_runner")

    def test_runner_classes_use_identical_manifest_and_artifact_contract(self) -> None:
        config = load_routing(ROOT / "config/weekly_smoke.yaml")
        hosted = build_smoke_matrix(config, source="home_depot_us", runner_class="github_hosted")["include"][0]
        persistent = build_smoke_matrix(config, source="home_depot_us", runner_class="persistent_browser")["include"][0]
        self.assertEqual(hosted["manifest"], persistent["manifest"])
        self.assertNotEqual(hosted["runs_on"], persistent["runs_on"])
        workflow = (ROOT / ".github/workflows/weekly-intelligence.yml").read_text()
        for artifact in ("collection_report.json", "checkpoint.json", "raw_evidence", "qa_report.json", "smoke_result.json"):
            self.assertIn(artifact, (ROOT / "docs/weekly_agents/OPERATIONS.md").read_text() + workflow)

    def test_workflow_is_manual_profile_free_and_schedule_disabled(self) -> None:
        path = ROOT / ".github/workflows/weekly-intelligence.yml"
        payload = yaml.safe_load(path.read_text())
        triggers = payload[True]
        self.assertNotIn("schedule", triggers)
        self.assertIn("workflow_dispatch", triggers)
        text = path.read_text()
        self.assertIn("matrix: ${{ fromJSON(needs.smoke-plan.outputs.matrix) }}", text)
        smoke_job = text.split("  source-smoke:", 1)[1].split("  smoke-summary:", 1)[0]
        self.assertNotIn("secrets.", smoke_job)
        self.assertNotIn("AZURE_", smoke_job)
        self.assertIn("browser.new_context(locale=\"en-US\")", (ROOT / "src/weekly_agents/smoke.py").read_text())
        self.assertNotIn("launch_persistent_context", text + (ROOT / "src/weekly_agents/smoke.py").read_text())
        self.assertNotIn("--user-data-dir", text)
        self.assertIn("if: always()", text)


if __name__ == "__main__":
    unittest.main()
