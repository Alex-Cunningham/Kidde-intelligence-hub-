from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Protocol


class NotificationSink(Protocol):
    def emit(self, event: dict[str, Any]) -> None: ...


EVENTS = frozenset({"RUN_STARTED", "SOURCE_COMPLETED", "SOURCE_BLOCKED", "QA_COMPLETE",
                    "APPROVAL_REQUIRED", "RUN_FAILED", "RUN_COMPLETED"})


def event_payload(name: str, run_id: str, *, status: str, source: str | None = None,
                  artifact: str | None = None) -> dict[str, Any]:
    if name not in EVENTS:
        raise ValueError(f"unsupported weekly notification event: {name}")
    return {"schema_version": "1.0.0", "event": name, "run_id": run_id,
            "occurred_at": datetime.now(timezone.utc).isoformat(), "status": status,
            "source": source, "artifact": artifact}


@dataclass
class NotificationBus:
    sinks: tuple[NotificationSink, ...] = ()

    def emit(self, event: dict[str, Any]) -> None:
        for sink in self.sinks:
            sink.emit(dict(event))
