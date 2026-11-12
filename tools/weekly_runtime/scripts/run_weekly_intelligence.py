#!/usr/bin/env python3
"""TruePoint-portable Monday collection through the human approval boundary."""
from __future__ import annotations

import argparse
import json
import os
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.orchestration.weekly import WeeklyOrchestrator, sha256_file, canonical_sha256  # noqa: E402
from src.processing.weekly_source import load_contract  # noqa: E402
from src.weekly_agents.collection import collect_source, playwright_fetcher  # noqa: E402
from src.weekly_agents.configuration import load_weekly_config, validate_environment  # noqa: E402
from src.weekly_agents.governance import review_run  # noqa: E402
from src.weekly_agents.operating import OperatingState, atomic_json, history_record, status_for_sources  # noqa: E402
from src.weekly_agents.notifications import event_payload  # noqa: E402


EXIT_PASS = 0
EXIT_PASS_WITH_EXCEPTIONS = 2
EXIT_BLOCKED = 3
EXIT_FAILED = 4


def arguments(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run bounded weekly intelligence collection")
    parser.add_argument("--config", type=Path, default=ROOT / "config/weekly.yaml")
    parser.add_argument("--mode", choices=("weekly_collection", "weekly_delta_supervised"),
                        default="weekly_collection")
    parser.add_argument("--run-id")
    parser.add_argument("--week-of", type=date.fromisoformat)
    parser.add_argument("--run-root", type=Path)
    parser.add_argument("--source", action="append", choices=("walmart_us", "home_depot_us", "lowes_us"))
    parser.add_argument("--max-workers", type=int, default=2)
    parser.add_argument("--no-collect", action="store_true", help="Initialize and validate only")
    parser.add_argument("--select-preflight", action="store_true", help="Run configured SELECT-only Azure preflights")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None, *, fetcher: Any = None) -> int:
    args = arguments(argv)
    config = load_weekly_config(args.config.resolve(), ROOT)
    if args.mode == "weekly_delta_supervised":
        args.select_preflight = True
    today = args.week_of or date.today()
    iso = today.isocalendar()
    run_id = args.run_id or f"{iso.year}-W{iso.week:02d}"
    configured_root = Path(str(config.get("paths", {}).get("run_root", "artifacts/weekly_runs")))
    run_root = (args.run_root or ROOT / configured_root / run_id).resolve()
    selected = set(args.source or ())
    sources = [(key, value) for key, value in config["sources"].items()
               if value.get("enabled", True) and (not selected or key in selected)]
    spec = _build_spec(config, run_id, today, run_root, sources)
    spec_path = run_root / "generated_run_spec.json"
    run_root.mkdir(parents=True, exist_ok=True)
    if spec_path.exists() and json.loads(spec_path.read_text()) != spec:
        raise ValueError("run ID already has a different immutable generated spec")
    _write_json(spec_path, spec)
    workflow = WeeklyOrchestrator(ROOT)
    state_path = workflow.start(spec_path, run_root)
    state = workflow.bind_processors(state_path)
    operating = OperatingState(run_root / "operating_state.json", run_id, today.isoformat(), state["spec_sha256"])
    if operating.state in {"FAILED", "BLOCKED", "APPROVED", "PERSISTING", "POSTFLIGHT", "READY_FOR_V2"}:
        raise ValueError(f"run cannot resume from {operating.state}; start a new supervised run")
    _advance(operating, "MANIFESTS_VALIDATED", artifact=str(spec_path))
    contracts = [load_contract(Path(state["sources"][key]["processing_contract"]["path"])) for key, _ in sources]
    environment = validate_environment(config)
    collection_results: dict[str, dict[str, Any]] = {}
    events = [event_payload("RUN_STARTED", run_id, status="INITIALIZED", artifact=str(spec_path))]
    _advance(operating, "COLLECTING")
    if not args.no_collect:
        page_fetcher = fetcher or playwright_fetcher(max(int(row.get("timeout_seconds", 45)) for _, row in sources))
        workers = max(1, min(args.max_workers, len(contracts), 3))
        with ThreadPoolExecutor(max_workers=workers) as pool:
            runnable = []
            for contract in contracts:
                hold = config.get("cloud_access_holds", {}).get(contract.source_key) if os.getenv("KIDDE_RUNNER_CLASS") == "github_hosted" else None
                if hold:
                    collection_results[contract.source_key] = {"validation_passed": False, "error_type": "SourceAccessHold", "error": str(hold)}
                else:
                    runnable.append(contract)
            future_map = {pool.submit(collect_source, contract, page_fetcher): contract for contract in runnable}
            for future in as_completed(future_map):
                contract = future_map[future]
                try:
                    collection_results[contract.source_key] = future.result()
                except Exception as exc:
                    collection_results[contract.source_key] = {"validation_passed": False,
                        "error_type": type(exc).__name__, "error": str(exc)[:1000]}
    _advance(operating, "COLLECTION_COMPLETE")
    _advance(operating, "QA_RUNNING")
    qa_path = run_root / "qa_report.json"
    qa = review_run(contracts, qa_path)
    _advance(operating, "QA_COMPLETE", artifact=str(qa_path))
    events.append(event_payload("QA_COMPLETE", run_id, status=qa["disposition"], artifact=str(qa_path)))
    processed: dict[str, str] = {}
    _advance(operating, "TRANSFORMING")
    for contract in contracts:
        source_qa = qa["sources"][contract.source_key]
        if source_qa["disposition"] != "GO":
            processed[contract.source_key] = "skipped_by_qa"
            events.append(event_payload("SOURCE_BLOCKED", run_id, status=source_qa["disposition"],
                                        source=contract.source_key, artifact=str(qa_path)))
            continue
        try:
            workflow.record_browser(state_path, contract.source_key, contract.report_path, contract.checkpoint)
            workflow.process_source(state_path, contract.source_key)
            processed[contract.source_key] = "transformed"
            events.append(event_payload("SOURCE_COMPLETED", run_id, status="TRANSFORMED",
                                        source=contract.source_key, artifact=contract.transformation_report_path))
        except Exception as exc:
            processed[contract.source_key] = "transform_failed"
            collection_results[contract.source_key] = {"validation_passed": False,
                "error_type": type(exc).__name__, "error": str(exc)[:1000]}
            events.append(event_payload("SOURCE_BLOCKED", run_id, status="TRANSFORM_FAILED",
                                        source=contract.source_key, artifact=str(state_path)))
    _advance(operating, "PREFLIGHT_RUNNING")
    if args.select_preflight:
        for contract in contracts:
            if processed.get(contract.source_key) != "transformed":
                continue
            if not environment["azure_select_available"]:
                processed[contract.source_key] = "preflight_blocked_missing_environment"
                continue
            try:
                workflow.preflight_source(state_path, contract.source_key)
                processed[contract.source_key] = "ready_for_approval"
            except Exception as exc:
                processed[contract.source_key] = "preflight_failed"
                collection_results[contract.source_key] = {"validation_passed": False,
                    "error_type": type(exc).__name__, "error": str(exc)[:1000]}
    final_state = workflow.load(state_path)
    report = _consolidated(run_id, today, run_root, contracts, qa, final_state,
                           collection_results, processed, environment, args.select_preflight,
                           bool(config.get("qa", {}).get("allow_partial_sources", False)))
    report_path = run_root / "weekly_run_report.json"
    report["source_access_holds"] = config.get("cloud_access_holds", {}) if os.getenv("KIDDE_RUNNER_CLASS") == "github_hosted" else {}
    report["mode"] = args.mode
    report["runner_class"] = os.getenv("KIDDE_RUNNER_CLASS", "local_or_unspecified")
    report["usage"] = {"ai_calls": 0, "tokens": 0, "browser_pages": sum(
        row.get("pages") or 0 for row in report["sources"].values()),
        "runtime_seconds": max(0, int((datetime.now(timezone.utc) - datetime.fromisoformat(operating.data["started_at"])).total_seconds())),
        "retries": 0}
    handoff = {"schema_version": "1.0.0", "run_id": run_id, "approved": False,
               "approval_status": "AWAITING_HUMAN", "run_summary": str(report_path),
               "qa_report": str(qa_path), "sources": {key: {
                   "status": row["status"], "targets": row["authorized_targets"],
                   "observations": row["raw_review_observations"],
                   "preflight": row["preflight_path"], "preflight_sha256": row["preflight_sha256"],
                   "manifest_sha256": row["manifest_sha256"],
                   "authorization_path": row["authorization_path"],
                   "exact_gated_persistence_command": row["exact_gated_write_command"]}
                   for key, row in report["sources"].items()},
               "exceptions": report["exceptions"], "production_write_executed": False,
               "power_bi_refresh_executed": False}
    handoff_path = run_root / "approval_handoff.json"
    atomic_json(handoff_path, handoff)
    report["approval_handoff"] = str(handoff_path)
    _advance(operating, "AWAITING_APPROVAL" if report["status"] in {"PASS", "PASS_WITH_SOURCE_EXCEPTION"}
             else "BLOCKED", artifact=str(handoff_path))
    report["operating_state"] = operating.state
    _write_json(report_path, report)
    (run_root / "weekly_run_report.md").write_text(_markdown(report), encoding="utf-8")
    _github_summary(run_root / "weekly_run_report.md")
    events.append(event_payload("APPROVAL_REQUIRED" if report["status"] in {"PASS", "PASS_WITH_SOURCE_EXCEPTION"}
                                else "RUN_FAILED", run_id, status=report["status"], artifact=str(handoff_path)))
    events.append(event_payload("RUN_COMPLETED", run_id, status=report["status"], artifact=str(report_path)))
    atomic_json(run_root / "notification_events.json", {"schema_version": "1.0.0", "events": events})
    atomic_json(run_root / "run_history.json", history_record(report, operating, runner_class=report["runner_class"]))
    print(json.dumps({"status": report["status"], "run_id": run_id,
                      "report": str(report_path), "message": report["message"],
                      "production_write_executed": False}))
    return {"PASS": EXIT_PASS, "PASS_WITH_SOURCE_EXCEPTION": EXIT_PASS_WITH_EXCEPTIONS,
            "PASS_WITH_EXCEPTIONS": EXIT_PASS_WITH_EXCEPTIONS,
            "BLOCKED": EXIT_BLOCKED}.get(report["status"], EXIT_FAILED)


def _advance(operating: OperatingState, destination: str, *, artifact: str | None = None) -> None:
    """Replay completed phases while preserving strict transitions for new work."""
    order = ("INITIALIZED", "MANIFESTS_VALIDATED", "COLLECTING", "COLLECTION_COMPLETE",
             "QA_RUNNING", "QA_COMPLETE", "TRANSFORMING", "PREFLIGHT_RUNNING", "AWAITING_APPROVAL")
    if operating.state in order and destination in order and order.index(operating.state) >= order.index(destination):
        return
    operating.advance(destination, artifact=artifact)


def _build_spec(config: dict[str, Any], run_id: str, week_of: date, run_root: Path,
                sources: list[tuple[str, dict[str, Any]]]) -> dict[str, Any]:
    rows = []
    for key, source in sources:
        template = (ROOT / source["target_manifest"]).resolve()
        manifest = json.loads(template.read_text())
        manifest.pop("content_sha256", None)
        manifest.update(run_id=run_id, week_of=week_of.isoformat(), template_sha256=sha256_file(template))
        manifest["content_sha256"] = canonical_sha256(manifest)
        bound = run_root / "manifests" / (key + ".json")
        bound.parent.mkdir(parents=True, exist_ok=True)
        if bound.exists() and json.loads(bound.read_text()) != manifest:
            raise ValueError("bound run manifest changed; preserve checkpoint and start a new run")
        if not bound.exists():
            _write_json(bound, manifest)
        rows.append({"source_key": key, "display_name": source["display_name"],
            "browser_required": True, "target_manifest": str(bound),
            "target_id_field": source["target_id_field"],
            "capture_root": str((run_root / "capture" / key).resolve()),
            "limits": {name: int(source[name]) for name in (
                "max_targets", "max_pages_per_target", "max_pages", "max_raw_reviews")},
            "collection_policy": {"mode": "weekly_delta", "consecutive_known_stop": 3},
            "commands": {}})
    return {"schema_version": "1.0.0", "run_id": run_id, "week_of": week_of.isoformat(),
            "maximum_freshness_days": 9,
            "retry_policy": {"maximum_attempts": max(int(row.get("browser_retries", 2)) for _, row in sources),
                             "backoff_seconds": [30, 120]},
            "sources": rows, "global_commands": {}}


def _consolidated(run_id: str, week_of: date, run_root: Path, contracts: list[Any],
                  qa: dict[str, Any], state: dict[str, Any], collection: dict[str, Any],
                  processed: dict[str, str], environment: dict[str, Any], requested_preflight: bool,
                  allow_partial: bool) -> dict[str, Any]:
    sources = {}
    exceptions = []
    for contract in contracts:
        report = json.loads(contract.report_path.read_text()) if contract.report_path.is_file() else {}
        totals = report.get("totals", {})
        disposition = qa["sources"][contract.source_key]["disposition"]
        if disposition != "GO":
            exceptions.extend(qa["sources"][contract.source_key]["findings"])
        if collection.get(contract.source_key, {}).get("validation_passed") is False:
            exceptions.append({"source": contract.source_key, "code": "COLLECTION_OR_PIPELINE_FAILURE",
                               "artifact": str(contract.report_path),
                               "detail": collection[contract.source_key].get("error_type", "source incomplete")})
        lock = state.get("sources", {}).get(contract.source_key, {}).get("review_authorization", {}).get("path")
        preflight = Path(contract.persistence_preflight_path)
        try:
            preflight_payload = json.loads(preflight.read_text()) if preflight.is_file() else {}
        except (OSError, json.JSONDecodeError):
            preflight_payload = {}
        transformation = Path(contract.transformation_report_path)
        try:
            transformed = json.loads(transformation.read_text()) if transformation.is_file() else {}
        except (OSError, json.JSONDecodeError):
            transformed = {}
        new_entities = transformed.get("weekly_overlap", {}).get("new_review_entities")
        stage = processed.get(contract.source_key, "not_collected")
        if stage in {"preflight_failed", "preflight_blocked_missing_environment", "transform_failed"}:
            exceptions.append({"source": contract.source_key, "code": stage.upper(),
                               "artifact": str(preflight if stage.startswith("preflight") else contract.transformation_report_path),
                               "detail": "source did not reach approval readiness"})
        sources[contract.source_key] = {"status": disposition, "authorized_targets": contract.target_count,
            "target_ids": state.get("sources", {}).get(contract.source_key, {}).get("target_ids", []),
            "targets": totals.get("targets_attempted"),
            "pages": totals.get("pages_captured"),
            "raw_review_observations": totals.get("raw_review_observations"),
            "new_ids_or_fingerprints": new_entities,
            "new_observations": len(new_entities) if isinstance(new_entities, list) else None,
            "exceptions": len(qa["sources"][contract.source_key]["findings"]),
            "pipeline_stage": stage,
            "manifest_sha256": contract.target_manifest_sha256,
            "preflight_path": str(preflight) if preflight.is_file() else None,
            "preflight_sha256": sha256_file(preflight) if preflight.is_file() else None,
            "authorization_path": lock,
            "exact_gated_write_command": _approval_command(state, contract.source_key)}
    source_status = {key: {"status": "GO" if row["status"] == "GO" and
                     row["pipeline_stage"] == "ready_for_approval" else "EXCEPTION"}
                     for key, row in sources.items()}
    hard_no_go = any(finding.get("disposition") == "NO-GO" and
                     finding.get("code") != "MISSING_ARTIFACT"
                     for source_qa in qa["sources"].values() for finding in source_qa["findings"])
    status = status_for_sources(source_status, allow_partial=allow_partial, hard_no_go=hard_no_go)
    ready = status == "PASS"
    artifacts = []
    for path in sorted(run_root.rglob("*")):
        if path.is_file() and not _looks_sensitive(path):
            artifacts.append({"path": str(path.relative_to(run_root)), "sha256": sha256_file(path)})
    return {"schema_version": "1.0.0", "run_id": run_id, "week_of": week_of.isoformat(),
            "started_at": state.get("created_at"), "ended_at": datetime.now(timezone.utc).isoformat(),
            "status": status, "sources": sources, "qa_disposition": qa["disposition"],
            "preflight_disposition": "READY_FOR_APPROVAL" if ready else "NOT_COMPLETE",
            "message": "Weekly intelligence ready for approval." if status in {"PASS", "PASS_WITH_SOURCE_EXCEPTION"}
                       else "Weekly intelligence blocked pending source review or SELECT-only preflight.",
            "production_write": "NOT EXECUTED", "production_write_executed": False,
            "human_approval_required": True, "environment_capabilities": environment,
            "model_usage": {"calls": 0, "reason": "deterministic extraction path"},
            "exceptions": exceptions, "artifacts": artifacts}


def _looks_sensitive(path: Path) -> bool:
    name = path.name.casefold()
    return any(token in name for token in (".env", "cookie", "credential", "secret", ".pem", ".key"))


def _approval_command(state: dict[str, Any], source_key: str) -> list[str] | None:
    source = state.get("sources", {}).get(source_key, {})
    lock = source.get("review_authorization", {}).get("path")
    if not lock or not Path(lock).is_file():
        return None
    payload = json.loads(Path(lock).read_text())
    return payload.get("exact_command") if payload.get("approved") is False else None


def _markdown(report: dict[str, Any]) -> str:
    rows = [f"# Weekly Intelligence — {report['run_id']}", "", report["message"], "",
            f"Overall: **{report['status']}**", ""]
    for key, source in report["sources"].items():
        rows.extend([f"## {key}", "", f"Status: {source['status']}",
                     f"Targets: {source['targets']}", f"Pages: {source['pages']}",
                     f"New observations: {source['new_observations']}",
                     f"Exceptions: {source['exceptions']}", ""])
    rows.extend([f"QA: {report['qa_disposition']}",
                 f"Preflight: {report['preflight_disposition']}", "",
                 "Production write: **NOT EXECUTED**", "",
                 "Next step: Human approval is required before any production write.", ""])
    return "\n".join(rows)


def _write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False, sort_keys=True) + "\n")


def _github_summary(markdown: Path) -> None:
    target = os.getenv("GITHUB_STEP_SUMMARY")
    if target:
        with Path(target).open("a", encoding="utf-8") as handle:
            handle.write(markdown.read_text(encoding="utf-8"))


if __name__ == "__main__":
    raise SystemExit(main())
