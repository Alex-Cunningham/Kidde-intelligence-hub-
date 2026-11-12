"""Durable, fail-closed control plane for a supervised weekly delta run."""
from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


STATES = (
    "INITIALIZED", "MANIFESTS_VALIDATED", "COLLECTING", "COLLECTION_COMPLETE",
    "QA_RUNNING", "QA_COMPLETE", "TRANSFORMING", "PREFLIGHT_RUNNING",
    "AWAITING_APPROVAL", "APPROVED", "PERSISTING", "POSTFLIGHT",
    "READY_FOR_V2", "FAILED", "BLOCKED",
)
NEXT = {left: {right} for left, right in zip(STATES[:9], STATES[1:10])}
NEXT.update({
    "APPROVED": {"PERSISTING"}, "PERSISTING": {"POSTFLIGHT"},
    "POSTFLIGHT": {"READY_FOR_V2"}, "READY_FOR_V2": set(),
    "FAILED": set(), "BLOCKED": set(),
})
for name in STATES[:-2]:
    NEXT[name].update({"FAILED", "BLOCKED"})


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def atomic_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(temporary, path)


class OperatingState:
    def __init__(self, path: Path, run_id: str, week: str, spec_sha256: str):
        self.path = path
        if path.exists():
            self.data = json.loads(path.read_text(encoding="utf-8"))
            if (self.data.get("run_id"), self.data.get("spec_sha256")) != (run_id, spec_sha256):
                raise ValueError("run ID already bound to a different weekly spec")
            if self.data.get("state") not in STATES:
                raise ValueError("invalid persisted operating state")
        else:
            self.data = {"schema_version": "1.0.0", "run_id": run_id, "week": week,
                         "spec_sha256": spec_sha256, "state": "INITIALIZED",
                         "started_at": _now(), "updated_at": _now(),
                         "history": [{"state": "INITIALIZED", "at": _now()}]}
            atomic_json(path, self.data)

    @property
    def state(self) -> str:
        return self.data["state"]

    def advance(self, destination: str, *, artifact: str | None = None) -> None:
        if destination == self.state:
            return
        if destination not in NEXT[self.state]:
            raise ValueError(f"illegal weekly transition: {self.state} -> {destination}")
        entry = {"state": destination, "at": _now()}
        if artifact:
            entry["artifact"] = artifact
        self.data["state"] = destination
        self.data["updated_at"] = entry["at"]
        self.data["history"].append(entry)
        atomic_json(self.path, self.data)


def status_for_sources(source_rows: dict[str, dict[str, Any]], *, allow_partial: bool,
                       hard_no_go: bool = False) -> str:
    if hard_no_go:
        return "BLOCKED"
    if not source_rows:
        return "BLOCKED"
    values = [row["status"] for row in source_rows.values()]
    if all(value == "GO" for value in values):
        return "PASS"
    if any(value == "GO" for value in values) and allow_partial:
        return "PASS_WITH_SOURCE_EXCEPTION"
    return "BLOCKED"


def history_record(report: dict[str, Any], state: OperatingState, *, runner_class: str) -> dict[str, Any]:
    sources = report["sources"]
    return {"schema_version": "1.0.0", "run_id": report["run_id"], "week": report["week_of"],
            "started_at": state.data["started_at"], "ended_at": report["ended_at"],
            "runner_class": runner_class, "state": state.state, "status": report["status"],
            "sources": list(sources), "targets": {key: row.get("target_ids") for key, row in sources.items()},
            "source_statuses": {key: row["status"] for key, row in sources.items()},
            "review_observations": {key: row.get("raw_review_observations") for key, row in sources.items()},
            "new_ids_or_fingerprints": {key: row.get("new_ids_or_fingerprints") for key, row in sources.items()},
            "exceptions": report["exceptions"], "ai_calls": report["usage"]["ai_calls"],
            "usage": report["usage"], "qa_status": report["qa_disposition"],
            "preflight_status": report["preflight_disposition"],
            "approval_status": "NOT_APPROVED", "persistence_status": "NOT_EXECUTED",
            "power_bi_refresh_status": "NOT_EXECUTED"}
