"""Target-scoped browser handoff; full-source processing remains separately gated."""
from __future__ import annotations

import json
import os
import tempfile
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from src.orchestration.weekly import WeeklyOrchestrationError, WeeklyOrchestrator, canonical_sha256, sha256_file, utc_now
from src.processing.weekly_source import load_contract, validate_weekly_capture
from src.weekly_agents.governance import review_source
from src.weekly_agents.collection import _parse, _target
from src.weekly_agents.operating import atomic_json


TARGET_FIELDS = {"walmart_us": "item_id", "home_depot_us": "internet_id",
                 "lowes_us": "lowes_product_id"}
PROGRESS_STATES = ("BROWSER_CAPTURE_REQUIRED", "PARTIAL_EVIDENCE_RECEIVED",
                   "PARTIAL_QA_PASSED", "SOURCE_PARTIALLY_COMPLETE", "SOURCE_COMPLETE")


def _inside(path: Path, root: Path) -> Path:
    resolved = path.resolve()
    try:
        resolved.relative_to(root.resolve())
    except ValueError as exc:
        raise WeeklyOrchestrationError(f"path leaves locked capture root: {path}") from exc
    return resolved


def _reference(parent: Path, value: str) -> Path:
    relative = Path(value)
    if relative.is_absolute() or ".." in relative.parts:
        raise WeeklyOrchestrationError("bundle file reference must be relative without traversal")
    return _inside(parent / relative, parent)


def _bundle_material(report_path: Path, checkpoint_path: Path, report: dict[str, Any],
                     raw_root: Path) -> dict[str, Any]:
    evidence = []
    seen = set()
    for row in report.get("evidence_files", []):
        for path_key, hash_key in (("evidence_path", "evidence_sha256"),
                                   ("raw_evidence_path", "raw_evidence_sha256"),
                                   ("structured_evidence_path", "structured_evidence_sha256")):
            if not row.get(path_key):
                continue
            path = _inside(Path(row[path_key]), raw_root)
            digest = row.get(hash_key)
            if not path.is_file() or sha256_file(path) != digest:
                raise WeeklyOrchestrationError(f"evidence missing or changed: {path}")
            relative = str(path.relative_to(raw_root.resolve()))
            if relative not in seen:
                evidence.append({"path": relative, "sha256": digest})
                seen.add(relative)
    if not evidence:
        raise WeeklyOrchestrationError("partial target bundle has no evidence")
    return {"report_sha256": sha256_file(report_path),
            "checkpoint_sha256": sha256_file(checkpoint_path),
            "evidence_files": sorted(evidence, key=lambda row: row["path"])}


def _validate_source_pages(contract: Any, target_row: dict[str, Any], report: dict[str, Any]) -> None:
    target = _target(contract.source_key, target_row)
    if len(report.get("evidence_files", [])) > contract.max_pages_per_target:
        raise WeeklyOrchestrationError("target exceeds locked page limit")
    for row in report.get("evidence_files", []):
        raw_path = row.get("evidence_path") or row.get("raw_evidence_path") or row.get("raw_path")
        structured_path = row.get("structured_evidence_path") or row.get("structured_path")
        raw = Path(raw_path).read_bytes()
        structured = json.loads(Path(structured_path).read_text()) if structured_path else None
        page_number = int(row.get("page_number", 1))
        captured_at = datetime.fromisoformat(str(structured.get("captured_at"))) if structured and structured.get("captured_at") else datetime.now(timezone.utc)
        parsed, _ = _parse(contract.source_key, target, page_number, captured_at, raw, structured)
        expected_count = row.get("raw_review_count", row.get("review_row_count", row.get("review_count")))
        if expected_count is None or len(parsed.reviews) != int(expected_count):
            raise WeeklyOrchestrationError("source parser review count differs from evidence report")
        if contract.source_key == "lowes_us" and int(row.get("offset", -1)) != parsed.observed_offset:
            raise WeeklyOrchestrationError("Lowe's report offset differs from parsed page")


def _merge_payloads(reports: list[dict[str, Any]], checkpoints: list[dict[str, Any]],
                    source_key: str) -> tuple[dict[str, Any], dict[str, Any]]:
    merged_report = dict(reports[0]); merged_checkpoint = dict(checkpoints[0])
    merged_report["evidence_files"] = [row for report in reports for row in report["evidence_files"]]
    merged_report["pagination_stops"] = [row for report in reports for row in report.get("pagination_stops", [])]
    merged_report["blocked_targets"] = []
    totals = dict(reports[0]["totals"])
    for name in ("pages_captured", "raw_review_observations", "active_evidence_file_count",
                 "total_immutable_evidence_file_count"):
        totals[name] = sum(int(report["totals"].get(name, 0)) for report in reports)
    totals.update({"targets_attempted": len(reports), "targets_completed": len(reports),
                   "targets_blocked": 0, "targets_skipped": 0})
    merged_report["totals"] = totals
    merged_report["restart_verification"] = {"validation_passed": True, "duplicate_refetches": 0,
        "pages_reused_hash_verified": sum(int(report.get("restart_verification", {}).get("pages_reused_hash_verified", 0)) for report in reports)}
    field = "targets" if source_key == "lowes_us" else "listings"
    if source_key == "lowes_us":
        merged_checkpoint[field] = [row for checkpoint in checkpoints for row in checkpoint[field]]
    else:
        merged_checkpoint[field] = {key: row for checkpoint in checkpoints for key, row in checkpoint[field].items()}
    return merged_report, merged_checkpoint


def _combined_qa(contract: Any, source: dict[str, Any], report: dict[str, Any],
                 checkpoint: dict[str, Any]) -> dict[str, Any] | None:
    accepted = source.get("partial_resume", {}).get("targets", {})
    prior = [row for row in accepted.values() if row["qa_status"] == "GO"]
    if not prior:
        return None
    for row in prior:
        bundle_path = Path(row["bundle_path"])
        if not bundle_path.is_file() or sha256_file(bundle_path) != row["bundle_sha256"]:
            raise WeeklyOrchestrationError("accepted target bundle changed")
        prior_report_path = Path(row["report_path"])
        prior_checkpoint_path = Path(row["checkpoint_path"])
        prior_report = json.loads(prior_report_path.read_text())
        digest = canonical_sha256(_bundle_material(prior_report_path, prior_checkpoint_path,
                                                   prior_report, Path(contract.raw_evidence_root)))
        if digest != row["evidence_bundle_sha256"]:
            raise WeeklyOrchestrationError("accepted target evidence bundle changed")
    reports = [json.loads(Path(row["report_path"]).read_text()) for row in prior] + [report]
    checkpoints = [json.loads(Path(row["checkpoint_path"]).read_text()) for row in prior] + [checkpoint]
    merged_report, merged_checkpoint = _merge_payloads(reports, checkpoints, contract.source_key)
    with tempfile.TemporaryDirectory(prefix="partial-qa-") as directory:
        report_path = Path(directory) / "report.json"
        checkpoint_path = Path(directory) / "checkpoint.json"
        atomic_json(report_path, merged_report)
        atomic_json(checkpoint_path, merged_checkpoint)
        merged_contract = replace(contract, collection_report_path=str(report_path),
                                  checkpoint_path=str(checkpoint_path))
        return review_source(merged_contract, governed_variant_rejection=True)


def target_request(workflow: WeeklyOrchestrator, state_path: Path, source_key: str,
                   target_id: str) -> dict[str, Any]:
    state = workflow.load(state_path)
    source = state["sources"].get(source_key)
    if source is None or target_id not in source["target_ids"]:
        raise WeeklyOrchestrationError("target is not in the locked source request")
    contract = load_contract(Path(source["processing_contract"]["path"]))
    manifest = json.loads(contract.manifest_path.read_text(encoding="utf-8"))
    key = TARGET_FIELDS[source_key]
    row = next(item for item in manifest["targets"] if str(item[key]) == target_id)
    request_path = state_path.parent / "browser_tasks" / f"{source_key}.md"
    expected_request_sha = (source.get("partial_resume", {}).get("source_request_sha256") or
                            source["stages"]["browser_collection"]["artifacts"][0]["sha256"])
    if not request_path.is_file() or sha256_file(request_path) != expected_request_sha:
        raise WeeklyOrchestrationError("locked browser request changed")
    return {"schema_version": "1.0.0", "run_id": state["run_id"], "source_key": source_key,
            "target_id": target_id, "target_row_sha256": canonical_sha256(row),
            "source_request_sha256": sha256_file(request_path),
            "manifest_sha256": contract.target_manifest_sha256,
            "checkpoint_version": "1.0.0", "approved": False,
            "capture_root": contract.capture_root, "raw_evidence_root": contract.raw_evidence_root,
            "evidence_schema_version": contract.evidence_schema_version}


def bundle_digest(workflow: WeeklyOrchestrator, state_path: Path, source_key: str,
                  report_path: Path, checkpoint_path: Path) -> str:
    state = workflow.load(state_path)
    source = state["sources"][source_key]
    contract = load_contract(Path(source["processing_contract"]["path"]))
    report_path = _inside(report_path, Path(contract.capture_root))
    checkpoint_path = _inside(checkpoint_path, Path(contract.capture_root))
    report = json.loads(report_path.read_text(encoding="utf-8"))
    return canonical_sha256(_bundle_material(report_path, checkpoint_path, report,
                                             Path(contract.raw_evidence_root)))


def prepare_bundle(workflow: WeeklyOrchestrator, state_path: Path, source_key: str,
                   target_id: str, report_path: Path, checkpoint_path: Path,
                   output_path: Path) -> Path:
    request = target_request(workflow, state_path, source_key, target_id)
    capture_root = Path(request["capture_root"])
    report_path = _inside(report_path, capture_root)
    checkpoint_path = _inside(checkpoint_path, capture_root)
    output_path = _inside(output_path, capture_root)
    if output_path.exists():
        raise WeeklyOrchestrationError("existing target bundle cannot be overwritten")
    digest = bundle_digest(workflow, state_path, source_key, report_path, checkpoint_path)
    bundle = {**request, "report_path": os.path.relpath(report_path, output_path.parent),
              "checkpoint_path": os.path.relpath(checkpoint_path, output_path.parent),
              "evidence_bundle_sha256": digest}
    if ".." in Path(bundle["report_path"]).parts or ".." in Path(bundle["checkpoint_path"]).parts:
        raise WeeklyOrchestrationError("bundle output must share a directory with report and checkpoint")
    atomic_json(output_path, bundle)
    return output_path


def record_target(workflow: WeeklyOrchestrator, state_path: Path, run_id: str,
                  source_key: str, target_id: str, bundle_path: Path) -> dict[str, Any]:
    state = workflow.load(state_path)
    if state["run_id"] != run_id:
        raise WeeklyOrchestrationError("partial target run ID differs from locked state")
    expected = target_request(workflow, state_path, source_key, target_id)
    source = state["sources"][source_key]
    stage = source["stages"]["browser_collection"]
    if not source.get("partial_resume") and len(stage.get("artifacts", [])) != 1:
        raise WeeklyOrchestrationError("cannot mix full-source and target resume artifacts")
    contract = load_contract(Path(source["processing_contract"]["path"]))
    bundle_path = _inside(bundle_path, Path(contract.capture_root))
    bundle = json.loads(bundle_path.read_text(encoding="utf-8"))
    for name in ("run_id", "source_key", "target_id", "target_row_sha256",
                 "source_request_sha256", "manifest_sha256", "checkpoint_version"):
        if bundle.get(name) != expected[name]:
            raise WeeklyOrchestrationError(f"partial target {name} differs from locked request")
    report_path = _reference(bundle_path.parent, str(bundle["report_path"]))
    checkpoint_path = _reference(bundle_path.parent, str(bundle["checkpoint_path"]))
    report = json.loads(report_path.read_text(encoding="utf-8"))
    checkpoint = json.loads(checkpoint_path.read_text(encoding="utf-8"))
    field = TARGET_FIELDS[source_key]
    if (int(report.get("totals", {}).get("targets_attempted", -1)) != 1 or
            int(report.get("totals", {}).get("targets_completed", -1)) != 1 or
            int(report.get("totals", {}).get("targets_blocked", -1)) != 0 or
            {str(row.get(field)) for row in report.get("evidence_files", [])} != {target_id}):
        raise WeeklyOrchestrationError("partial report must contain one complete authorized target")
    checkpoint_targets = (set(checkpoint.get("listings", {})) if source_key != "lowes_us" else
                          {str(row.get("lowes_product_id")) for row in checkpoint.get("targets", [])})
    if checkpoint_targets != {target_id} or checkpoint.get("schema_version") != expected["checkpoint_version"]:
        raise WeeklyOrchestrationError("partial checkpoint contains an extra target or wrong version")
    material = _bundle_material(report_path, checkpoint_path, report, Path(contract.raw_evidence_root))
    if canonical_sha256(material) != bundle.get("evidence_bundle_sha256"):
        raise WeeklyOrchestrationError("evidence bundle hash mismatch")
    target_contract = replace(contract, collection_report_path=str(report_path),
                              checkpoint_path=str(checkpoint_path))
    validate_weekly_capture(target_contract)
    manifest = json.loads(contract.manifest_path.read_text(encoding="utf-8"))
    target_row = next(row for row in manifest["targets"] if str(row[field]) == target_id)
    _validate_source_pages(contract, target_row, report)
    prior = source.get("partial_resume", {}).get("targets", {}).get(target_id)
    if prior and prior["qa_status"] == "GO":
        if prior["evidence_bundle_sha256"] != bundle["evidence_bundle_sha256"] or prior["bundle_sha256"] != sha256_file(bundle_path):
            raise WeeklyOrchestrationError("accepted target evidence cannot be replaced")
        return state
    if stage["status"] in {"completed", "blocked", "failed"}:
        raise WeeklyOrchestrationError("source browser stage is already terminal")
    qa = review_source(target_contract, target_scope=target_id)
    if qa["decision_code"] == "GO":
        combined = _combined_qa(contract, source, report, checkpoint)
        if combined and combined["decision_code"] != "GO":
            if any(row["code"] in {"EVIDENCE_HASH_MISMATCH", "MISSING_EVIDENCE",
                                      "MANIFEST_HASH_MISMATCH", "CHECKPOINT_SCOPE"}
                   for row in combined["findings"]):
                raise WeeklyOrchestrationError("accepted source evidence failed cross-target integrity QA")
            qa["findings"].extend(combined["findings"])
            qa["decision_code"] = combined["decision_code"]
            qa["disposition"] = combined["disposition"]
    target_qa_path = state_path.parent / "target_qa" / source_key / f"{target_id}.json"
    atomic_json(target_qa_path, qa)
    progress = source.setdefault("partial_resume", {"status": "BROWSER_CAPTURE_REQUIRED",
                                                    "targets": {}, "history": [],
                                                    "source_request_sha256": expected["source_request_sha256"]})
    _progress(progress, "PARTIAL_EVIDENCE_RECEIVED", target_id)
    if qa["decision_code"] != "GO":
        progress["targets"][target_id] = {"capture_status": "received", "qa_status": qa["decision_code"],
            "evidence_bundle_sha256": bundle["evidence_bundle_sha256"], "bundle_sha256": sha256_file(bundle_path),
            "qa_artifact": str(target_qa_path),
            "review_count": int(report["totals"]["raw_review_observations"]),
            "variant_exceptions": qa["variant_exceptions"], "completed_at": None}
        _save_progress(workflow, state_path, state, source_key)
        return state
    _progress(progress, "PARTIAL_QA_PASSED", target_id)
    progress["targets"][target_id] = {"capture_status": "accepted", "qa_status": "GO",
        "evidence_bundle_sha256": bundle["evidence_bundle_sha256"], "bundle_sha256": sha256_file(bundle_path),
        "bundle_path": str(bundle_path), "report_path": str(report_path),
        "checkpoint_path": str(checkpoint_path), "qa_artifact": str(target_qa_path),
        "review_count": int(report["totals"]["raw_review_observations"]),
        "variant_exceptions": qa["variant_exceptions"], "completed_at": utc_now()}
    completed = sum(row["qa_status"] == "GO" for row in progress["targets"].values())
    if completed < source["target_count"]:
        _progress(progress, "SOURCE_PARTIALLY_COMPLETE", target_id)
        source["stages"]["browser_collection"]["status"] = "waiting_human"
        _save_progress(workflow, state_path, state, source_key)
        return state
    _merge_complete_source(workflow, state_path, state, source_key, contract)
    return workflow.load(state_path)


def _progress(progress: dict[str, Any], status: str, target_id: str) -> None:
    if status not in PROGRESS_STATES:
        raise WeeklyOrchestrationError("invalid partial target state")
    permitted = {"BROWSER_CAPTURE_REQUIRED": {"PARTIAL_EVIDENCE_RECEIVED"},
                 "PARTIAL_EVIDENCE_RECEIVED": {"PARTIAL_QA_PASSED", "PARTIAL_EVIDENCE_RECEIVED"},
                 "PARTIAL_QA_PASSED": {"SOURCE_PARTIALLY_COMPLETE", "SOURCE_COMPLETE"},
                 "SOURCE_PARTIALLY_COMPLETE": {"PARTIAL_EVIDENCE_RECEIVED"},
                 "SOURCE_COMPLETE": set()}
    current = progress["status"]
    if status not in permitted[current]:
        raise WeeklyOrchestrationError(f"illegal partial target transition: {current} -> {status}")
    progress["status"] = status
    progress["history"].append({"status": status, "target_id": target_id, "at": utc_now()})


def _save_progress(workflow: WeeklyOrchestrator, state_path: Path, state: dict[str, Any],
                   source_key: str) -> None:
    source = state["sources"][source_key]
    progress = source["partial_resume"]
    accepted = {key for key, row in progress["targets"].items() if row["qa_status"] == "GO"}
    progress["source_progress"] = {"completed_targets": len(accepted),
        "total_targets": source["target_count"], "outstanding_targets": source["target_count"] - len(accepted),
        "outstanding_target_ids": sorted(set(source["target_ids"]) - accepted),
        "status": progress["status"], "approved": False, "production_write_executed": False}
    source["metrics"].update({"targets_completed": len(accepted),
        "targets_outstanding": source["target_count"] - len(accepted),
        "raw_reviews": sum(int(row.get("review_count", 0)) for row in progress["targets"].values()
                           if row["qa_status"] == "GO")})
    source["stages"]["browser_collection"]["metrics"].update(source["metrics"])
    workflow._event(state, "partial_target_checkpoint", source_key,
                    {"completed": len(accepted), "total": source["target_count"]})
    workflow._save(state_path, state)
    workflow.write_summary(state_path)
    atomic_json(state_path.parent / "target_progress" / f"{source_key}.json", progress)
    history_path = state_path.parent / "run_history.json"
    history = json.loads(history_path.read_text()) if history_path.is_file() else {
        "schema_version": "1.0.0", "run_id": state["run_id"], "week": state["week_of"]}
    history.setdefault("target_progress", {})[source_key] = progress["targets"]
    history.setdefault("source_progress", {})[source_key] = progress["source_progress"]
    atomic_json(history_path, history)


def _merge_complete_source(workflow: WeeklyOrchestrator, state_path: Path,
                           state: dict[str, Any], source_key: str, contract: Any) -> None:
    source = state["sources"][source_key]
    progress = source["partial_resume"]
    accepted = progress["targets"]
    if set(accepted) != set(source["target_ids"]) or any(row["qa_status"] != "GO" for row in accepted.values()):
        raise WeeklyOrchestrationError("source cannot complete with outstanding targets")
    reports = [json.loads(Path(accepted[key]["report_path"]).read_text()) for key in source["target_ids"]]
    checkpoints = [json.loads(Path(accepted[key]["checkpoint_path"]).read_text()) for key in source["target_ids"]]
    merged_report, merged_checkpoint = _merge_payloads(reports, checkpoints, source_key)
    atomic_json(contract.report_path, merged_report)
    atomic_json(contract.checkpoint, merged_checkpoint)
    validate_weekly_capture(contract)
    _progress(progress, "SOURCE_COMPLETE", source["target_ids"][-1])
    _save_progress(workflow, state_path, state, source_key)
    workflow.record_browser(state_path, source_key, contract.report_path, contract.checkpoint)
