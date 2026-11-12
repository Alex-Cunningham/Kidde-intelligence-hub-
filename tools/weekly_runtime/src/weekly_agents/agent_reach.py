from __future__ import annotations

from typing import Any


class AgentReachAdapter:
    """Feature-gated interface only; no package is downloaded or executed here."""

    def __init__(self, config: dict[str, Any]) -> None:
        self.config = config

    @property
    def available(self) -> bool:
        return bool(self.config.get("enabled") and self.config.get("pinned_version"))

    def collect(self, *_: Any, **__: Any) -> None:
        if not self.available:
            raise RuntimeError("Agent-Reach fallback is disabled")
        raise RuntimeError("Agent-Reach activation requires a separately reviewed pinned integration")
