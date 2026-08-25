#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import logging
import sys
from dataclasses import asdict
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from config.settings import Settings  # noqa: E402
from src.intelligence.persistence import validate_persistence_manifest  # noqa: E402
from src.intelligence.persistence_runner import BackendV1PersistenceRunner  # noqa: E402
from src.intelligence.validation import (  # noqa: E402
    DATASET_ORIGIN,
    EXPECTED_BACKEND_V1_COUNTS,
)
from src.processing.failure_reporting import sanitize_error_message  # noqa: E402


DEFAULT_EXPORT = Path("exports/backend_v1_intelligence_2026-08-24.json")


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Preflight and optionally persist governed Backend V1 intelligence"
    )
    parser.add_argument("--file", type=Path, default=DEFAULT_EXPORT)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--read-only-preflight",
        action="store_true",
        help="Contact Azure using SELECT-only identity and key checks; always rollback",
    )
    mode.add_argument(
        "--write-db",
        action="store_true",
        help="Persist one atomic intelligence transaction; also requires ALLOW_AZURE_SQL_WRITES=true",
    )
    parser.add_argument("--dataset-origin", default=DATASET_ORIGIN)
    return parser.parse_args(argv)


def load_export(path: Path) -> dict:
    try:
        output = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"could not load governed intelligence export {path}: {exc}") from exc
    manifest = validate_persistence_manifest(output)
    actual = {
        "reviews": manifest["review_analysis_count"],
        "review_analyses": manifest["review_analysis_count"],
        "theme_assignments": manifest["theme_assignment_count"],
        "calculated_metrics": manifest["calculated_metric_count"],
        "intelligence_signals": manifest["intelligence_signal_count"],
        "signal_review_links": sum(
            len(row["supporting_review_ids"])
            for row in output["intelligence_signals"]
        ),
        "signal_metric_links": sum(
            len(row["supporting_calculated_metric_keys"])
            for row in output["intelligence_signals"]
        ),
    }
    actual["total_evidence_links"] = (
        actual["signal_review_links"] + actual["signal_metric_links"]
    )
    canonical_subset = {
        key: EXPECTED_BACKEND_V1_COUNTS[key]
        for key in actual
    }
    if actual != canonical_subset:
        raise ValueError(
            f"export does not match the approved Backend V1 population: {actual}"
        )
    return output


def local_dry_run_summary(output: dict, *, dataset_origin: str) -> dict:
    manifest = validate_persistence_manifest(output)
    review_links = sum(
        len(row["supporting_review_ids"])
        for row in output["intelligence_signals"]
    )
    metric_links = sum(
        len(row["supporting_calculated_metric_keys"])
        for row in output["intelligence_signals"]
    )
    return {
        "mode": "dry_run",
        "dataset_origin": dataset_origin,
        "local_export_valid": True,
        "identities_resolved": 0,
        "identities_missing": [],
        "identity_conflicts": [],
        "database_identity_status": "not_evaluated",
        "expected_creates_if_database_is_empty": {
            "review_analyses": manifest["review_analysis_count"],
            "theme_assignments": manifest["theme_assignment_count"],
            "calculated_metrics": manifest["calculated_metric_count"],
            "intelligence_signals": manifest["intelligence_signal_count"],
            "evidence_links": review_links + metric_links,
        },
        "expected_reuses": "requires --read-only-preflight",
        "writes_enabled": False,
        "azure_contacted": False,
    }


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    try:
        output = load_export(args.file)
    except ValueError as exc:
        logging.error("Intelligence persistence stopped safely: %s", exc)
        return 2
    settings = Settings.from_env()
    if not args.read_only_preflight and not args.write_db:
        print(
            json.dumps(
                local_dry_run_summary(output, dataset_origin=args.dataset_origin),
                indent=2,
            )
        )
        return 0
    if args.write_db and not settings.allow_azure_sql_writes:
        logging.error(
            "Database write blocked: --write-db also requires ALLOW_AZURE_SQL_WRITES=true"
        )
        return 3
    runner = BackendV1PersistenceRunner(settings)
    try:
        if args.read_only_preflight:
            result = runner.read_only_preflight(
                output, dataset_origin=args.dataset_origin
            )
        else:
            result = runner.persist(output, dataset_origin=args.dataset_origin)
    except Exception as exc:
        logging.error(
            "Backend V1 intelligence %s failed: %s",
            "persistence" if args.write_db else "read-only preflight",
            sanitize_error_message(str(exc)),
        )
        return 1
    print(json.dumps(asdict(result), indent=2, ensure_ascii=False))
    if args.read_only_preflight:
        return 0 if result.persistence_plan.get("persistence_plan_valid") else 2
    return 0 if result.committed else 1


if __name__ == "__main__":
    raise SystemExit(main())
