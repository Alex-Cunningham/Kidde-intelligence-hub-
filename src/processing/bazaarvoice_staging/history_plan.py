"""Metadata-only monthly planning over verified offline Bazaarvoice runs."""
from __future__ import annotations

import hashlib
import json
from collections import Counter
from datetime import date, timedelta
from pathlib import Path

from .stage import sha256, verify


def canonical_bytes(value: object) -> bytes:
    return (json.dumps(value, sort_keys=True, indent=2, ensure_ascii=False) + "\n").encode()


def resume_decision(run_dir: Path) -> str:
    """Never amend a run, even when incomplete or corrupt."""
    if not run_dir.exists():
        return "AWAIT_INPUTS_NEW_RUN_ONLY"
    try:
        return "REUSE_VERIFIED_SEAL" if verify(run_dir) else "HOLD_INTEGRITY_FAILURE"
    except (OSError, ValueError, KeyError, TypeError):
        return "HOLD_INCOMPLETE_OR_INVALID_RUN"


def build_plan(*, as_of: date, runs_root: Path) -> dict:
    start = date(2024, 1, 1)
    if as_of < start:
        raise ValueError("as_of precedes historical start")
    runs = []
    counts = Counter()
    observed = {}
    seen = {}
    counted_in_window = set()
    excluded = Counter()
    duplicate_count = conflict_count = 0
    for run_dir in sorted(runs_root.iterdir()) if runs_root.exists() else []:
        if not run_dir.is_dir():
            continue
        decision = resume_decision(run_dir)
        item = {"run_id": run_dir.name, "resume_decision": decision}
        if decision != "REUSE_VERIFIED_SEAL":
            runs.append(item)
            continue
        manifest = json.loads((run_dir / "manifest.json").read_text())
        item.update({"manifest_sha256": sha256(run_dir / "manifest.json"),
                     "files": [{k: evidence[k] for k in
                                ("kind", "original_filename", "sha256", "row_count", "headers")}
                               for evidence in manifest["raw_evidence"]],
                     "quarantined_rows": manifest["quarantined_rows"]})
        run_excluded = Counter()
        for line in (run_dir / "staged.jsonl").read_text().splitlines():
            row = json.loads(line)
            submitted = date.fromisoformat(row["review_submission_date"])
            key = (row["source_kind"], row["destination_instance"], row["review_id"])
            record_hash = row["record_sha256"]
            # Audit all verified observations before the analytical date filter.
            # An out-of-window changed date must not conceal identity conflicts.
            prior_hashes = seen.setdefault(key, set())
            duplicate_count += int(record_hash in prior_hashes)
            conflict_count += int(bool(prior_hashes) and record_hash not in prior_hashes)
            prior_hashes.add(record_hash)
            if not start <= submitted <= as_of:
                reason = "before_start" if submitted < start else "after_cutoff"
                run_excluded[reason] += 1
                excluded[reason] += 1
                continue
            month_key = (submitted.strftime("%Y-%m"), row["source_kind"])
            observed.setdefault(month_key, set()).add(run_dir.name)
            # Monthly counts are provisional when any identity conflicts exist.
            # A prior outside-window observation must not suppress this count.
            monthly_identity = (month_key, key)
            if monthly_identity not in counted_in_window:
                counts[month_key] += 1
                counted_in_window.add(monthly_identity)
        item["excluded_out_of_window_observations"] = {
            "before_start": run_excluded["before_start"],
            "after_cutoff": run_excluded["after_cutoff"],
            "total": sum(run_excluded.values())}
        runs.append(item)
    batches = []
    cursor = start
    while cursor <= as_of:
        following = date(cursor.year + (cursor.month == 12), cursor.month % 12 + 1, 1)
        end = min(following, as_of + timedelta(days=1))
        for kind in ("native", "network"):
            key = (cursor.strftime("%Y-%m"), kind)
            has_evidence = key in observed
            batch = {"batch_id": f"bv-{kind}-{key[0]}", "source_kind": kind,
                     "submission_start_inclusive": cursor.isoformat(),
                     "submission_end_exclusive": end.isoformat(),
                     "partial_calendar_month": end != following,
                     "source_date_timezone": "unverified",
                     "scope": "Kidde source observations; historical eligible roster unverified",
                     "availability": "PARTIAL_OBSERVED" if has_evidence else "UNAVAILABLE",
                     "evidence_runs": sorted(observed.get(key, [])),
                     "observed_distinct_identities": counts[key] if has_evidence else None,
                     "expected_row_count": None,
                     "expected_filenames": [],
                     "export_report_ids": [],
                     "retry_state": "AWAIT_COVERAGE_PROOF" if has_evidence else "AWAIT_SOURCE_FILE",
                     "validation_state": "HOLD_IDENTITY_CONFLICT" if conflict_count else "COVERAGE_UNVERIFIED",
                     "complete": False}
            batch["batch_manifest_sha256"] = hashlib.sha256(canonical_bytes(batch)).hexdigest()
            batches.append(batch)
        cursor = following
    return {"schema_version": 1, "as_of_local_date": as_of.isoformat(),
            "as_of_timezone": "America/Chicago", "start": start.isoformat(),
            "date_basis": "Source displayed Review Submission Date; posted/client equivalence unapproved",
            "historical_export_readiness_assessed_by_planner": False,
            "acquisition_decision_reference": "data/manual/current_state.json",
            "acquisition_authorized_by_plan": False,
            "source_runs": runs, "batches": batches,
            "summary": {"months": len(batches) // 2, "batches": len(batches),
                        "partial_observed_batches": sum(b["availability"] == "PARTIAL_OBSERVED" for b in batches),
                        "unavailable_batches": sum(b["availability"] == "UNAVAILABLE" for b in batches),
                        "proven_complete_batches": 0,
                        "excluded_out_of_window_observations": {
                            "before_start": excluded["before_start"],
                            "after_cutoff": excluded["after_cutoff"],
                            "total": sum(excluded.values())},
                        "cross_run_duplicate_observations": duplicate_count,
                        "cross_run_conflicting_identities": conflict_count},
            "blockers": ["Missing monthly source files and export-scope manifests",
                         "Historical product roster and effective periods unverified",
                         "Client posted/submitted date semantics unapproved",
                         "Network destination crosswalk and syndication origin unresolved",
                         "Report service monthly export reliability unproven"],
            "production_write_executed": False, "reports_submitted": False}
