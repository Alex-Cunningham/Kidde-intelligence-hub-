#!/usr/bin/env python3
"""CLI for the governed Kidde Intelligence Hub weekly workflow."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.orchestration.weekly import WeeklyOrchestrator, WeeklyOrchestrationError  # noqa: E402
from src.weekly_agents.partial_resume import bundle_digest, prepare_bundle, record_target, target_request  # noqa: E402


def parser() -> argparse.ArgumentParser:
    result = argparse.ArgumentParser(description="Restartable weekly portfolio orchestration")
    sub = result.add_subparsers(dest="operation", required=True)
    start = sub.add_parser("start")
    start.add_argument("--spec", type=Path, required=True)
    start.add_argument("--run-root", type=Path)
    status = sub.add_parser("status")
    status.add_argument("--state", type=Path, required=True)
    bind = sub.add_parser("bind-processors")
    bind.add_argument("--state", type=Path, required=True)
    browser = sub.add_parser("record-browser")
    browser.add_argument("--state", type=Path, required=True)
    browser.add_argument("--source", required=True)
    browser.add_argument("--resume-scope", choices=("source", "target"), default="source")
    browser.add_argument("--run-id")
    browser.add_argument("--target-id")
    browser.add_argument("--evidence-artifact", type=Path)
    browser.add_argument("--report", type=Path)
    browser.add_argument("--checkpoint", type=Path)
    target = sub.add_parser("target-request")
    target.add_argument("--state", type=Path, required=True)
    target.add_argument("--source", required=True)
    target.add_argument("--target-id", required=True)
    digest = sub.add_parser("target-bundle-hash")
    digest.add_argument("--state", type=Path, required=True)
    digest.add_argument("--source", required=True)
    digest.add_argument("--report", type=Path, required=True)
    digest.add_argument("--checkpoint", type=Path, required=True)
    prepare = sub.add_parser("prepare-target-bundle")
    prepare.add_argument("--state", type=Path, required=True)
    prepare.add_argument("--source", required=True)
    prepare.add_argument("--target-id", required=True)
    prepare.add_argument("--report", type=Path, required=True)
    prepare.add_argument("--checkpoint", type=Path, required=True)
    prepare.add_argument("--output", type=Path, required=True)
    process = sub.add_parser("process-source")
    process.add_argument("--state", type=Path, required=True)
    process.add_argument("--source", required=True)
    preflight = sub.add_parser("register-review-preflight")
    preflight.add_argument("--state", type=Path, required=True)
    preflight.add_argument("--source", required=True)
    preflight.add_argument("--result", type=Path, required=True)
    invoke_preflight = sub.add_parser("preflight-source")
    invoke_preflight.add_argument("--state", type=Path, required=True)
    invoke_preflight.add_argument("--source", required=True)
    v2_preflight = sub.add_parser("register-v2-preflight")
    v2_preflight.add_argument("--state", type=Path, required=True)
    v2_preflight.add_argument("--source", required=True)
    v2_preflight.add_argument("--result", type=Path, required=True)
    run = sub.add_parser("run-stage")
    run.add_argument("--state", type=Path, required=True)
    run.add_argument("--source")
    run.add_argument("--stage", required=True)
    run.add_argument("--execute", action="store_true")
    run.add_argument("--authorization-lock", type=Path)
    record = sub.add_parser("record-result")
    record.add_argument("--state", type=Path, required=True)
    record.add_argument("--source")
    record.add_argument("--stage", required=True)
    record.add_argument("--result", type=Path, required=True)
    authorize = sub.add_parser("authorize-stage")
    authorize.add_argument("--state", type=Path, required=True)
    authorize.add_argument("--source", required=True)
    authorize.add_argument("--stage", required=True)
    authorize.add_argument("--authorization-lock", type=Path, required=True)
    retry = sub.add_parser("retry-stage")
    retry.add_argument("--state", type=Path, required=True)
    retry.add_argument("--source", required=True)
    retry.add_argument("--stage", required=True)
    summary = sub.add_parser("summary")
    summary.add_argument("--state", type=Path, required=True)
    handoff = sub.add_parser("power-bi-handoff")
    handoff.add_argument("--state", type=Path, required=True)
    return result


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    workflow = WeeklyOrchestrator(ROOT)
    try:
        if args.operation == "start":
            state_path = workflow.start(args.spec, args.run_root)
            output = workflow.load(state_path)
            output["state_path"] = str(state_path)
            output["summary_path"] = str(state_path.parent / "summary.md")
        elif args.operation == "status":
            output = workflow.load(args.state)
        elif args.operation == "bind-processors":
            output = workflow.bind_processors(args.state)
        elif args.operation == "record-browser":
            if args.resume_scope == "target":
                if not (args.run_id and args.target_id and args.evidence_artifact):
                    raise ValueError("target resume requires run-id, target-id, and evidence-artifact")
                output = record_target(workflow, args.state, args.run_id, args.source,
                                       args.target_id, args.evidence_artifact)
            else:
                if not (args.report and args.checkpoint):
                    raise ValueError("source resume requires report and checkpoint")
                output = workflow.record_browser(args.state, args.source, args.report, args.checkpoint)
        elif args.operation == "target-request":
            output = target_request(workflow, args.state, args.source, args.target_id)
        elif args.operation == "target-bundle-hash":
            output = {"evidence_bundle_sha256": bundle_digest(workflow, args.state, args.source,
                                                                args.report, args.checkpoint)}
        elif args.operation == "prepare-target-bundle":
            output = {"bundle_path": str(prepare_bundle(workflow, args.state, args.source,
                            args.target_id, args.report, args.checkpoint, args.output))}
        elif args.operation == "process-source":
            output = workflow.process_source(args.state, args.source)
        elif args.operation == "register-review-preflight":
            output = workflow.register_review_preflight(args.state, args.source, args.result)
        elif args.operation == "preflight-source":
            output = workflow.preflight_source(args.state, args.source)
        elif args.operation == "register-v2-preflight":
            output = workflow.register_v2_preflight(args.state, args.source, args.result)
        elif args.operation == "run-stage":
            output = workflow.run_stage(
                args.state, args.source, args.stage, execute=args.execute,
                authorization_lock=args.authorization_lock,
            )
        elif args.operation == "record-result":
            output = workflow.record_result(args.state, args.source, args.stage, args.result)
        elif args.operation == "authorize-stage":
            output = workflow.authorize_stage(
                args.state, args.source, args.stage, args.authorization_lock
            )
        elif args.operation == "retry-stage":
            output = workflow.retry_stage(args.state, args.source, args.stage)
        elif args.operation == "summary":
            summary_path = workflow.write_summary(args.state)
            output = {"validation_passed": True, "summary_path": str(summary_path)}
        else:
            handoff_path = workflow.write_power_bi_handoff(args.state)
            output = {"validation_passed": True, "handoff_path": str(handoff_path)}
        print(json.dumps(output, indent=2))
        return 0
    except (WeeklyOrchestrationError, OSError, ValueError, json.JSONDecodeError) as exc:
        print(json.dumps({"validation_passed": False, "error": str(exc), "writes_enabled": False}, indent=2))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
