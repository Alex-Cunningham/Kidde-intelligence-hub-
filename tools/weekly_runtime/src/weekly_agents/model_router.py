from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol


class ReasoningProvider(Protocol):
    def reason(self, *, model: str, task: str, evidence: dict[str, Any]) -> dict[str, Any]: ...


@dataclass
class BoundedModelRouter:
    config: dict[str, Any]
    provider: ReasoningProvider | None = None

    def __post_init__(self) -> None:
        self.calls: dict[str, int] = {}
        self.total_calls = 0
        self.tokens = 0
        self.retries = 0

    def reason(self, source_key: str, task: str, evidence: dict[str, Any], *, fallback: bool = False,
               escalation: bool = False, human_invoked: bool = False) -> dict[str, Any]:
        if not self.config.get("enabled", False) or self.provider is None:
            raise RuntimeError("model reasoning is disabled")
        if escalation and not human_invoked:
            raise RuntimeError("escalation requires a human invocation")
        maximum = int(self.config.get("max_reasoning_calls_per_source", 0))
        used = self.calls.get(source_key, 0)
        if used >= maximum:
            raise RuntimeError(f"{source_key}: model reasoning call limit reached")
        if self.total_calls >= int(self.config.get("max_total_calls_per_run", maximum * 3)):
            raise RuntimeError("run model reasoning call limit reached")
        if fallback and self.retries >= int(self.config.get("max_retries", 0)):
            raise RuntimeError("model retry limit reached")
        self.calls[source_key] = used + 1
        self.total_calls += 1
        if fallback:
            self.retries += 1
        model = str(self.config["escalation" if escalation else "fallback" if fallback else "routine"])
        result = self.provider.reason(model=model, task=task, evidence=evidence)
        usage = result.get("usage", {}) if isinstance(result, dict) else {}
        self.tokens += int(usage.get("total_tokens", 0))
        return result

    def summary(self) -> dict[str, Any]:
        return {"ai_calls": self.total_calls, "tokens": self.tokens,
                "retries": self.retries, "per_source_calls": dict(self.calls)}
