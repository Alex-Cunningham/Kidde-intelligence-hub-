from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import yaml


class WeeklyConfigurationError(ValueError):
    pass


def load_weekly_config(path: Path, root: Path) -> dict[str, Any]:
    payload = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict) or payload.get("schema_version") != "1.0.0":
        raise WeeklyConfigurationError("unsupported weekly configuration")
    sources = payload.get("sources")
    if not isinstance(sources, dict) or not sources:
        raise WeeklyConfigurationError("weekly configuration has no sources")
    for key, source in sources.items():
        if not isinstance(source, dict):
            raise WeeklyConfigurationError(f"{key}: source configuration must be an object")
        manifest = Path(str(source.get("target_manifest", "")))
        if manifest.is_absolute():
            raise WeeklyConfigurationError(f"{key}: target_manifest must be repository-relative")
        resolved = (root / manifest).resolve()
        try:
            resolved.relative_to(root.resolve())
        except ValueError as exc:
            raise WeeklyConfigurationError(f"{key}: target_manifest leaves repository") from exc
        if source.get("enabled", True) and not resolved.is_file():
            raise WeeklyConfigurationError(f"{key}: target manifest is missing: {manifest}")
        for name in ("max_targets", "max_pages_per_target", "max_pages", "max_raw_reviews"):
            if int(source.get(name, 0)) <= 0:
                raise WeeklyConfigurationError(f"{key}: invalid {name}")
    model = payload.get("model", {})
    if int(model.get("max_reasoning_calls_per_source", 0)) < 0:
        raise WeeklyConfigurationError("model call limit cannot be negative")
    if int(model.get("max_total_calls_per_run", 0)) < 0 or int(model.get("max_retries", 0)) < 0:
        raise WeeklyConfigurationError("model run or retry limit cannot be negative")
    agent_reach = payload.get("agent_reach", {})
    if agent_reach.get("enabled") and not agent_reach.get("pinned_version"):
        raise WeeklyConfigurationError("Agent-Reach requires a pinned_version when enabled")
    return payload


def validate_environment(config: dict[str, Any]) -> dict[str, Any]:
    """Report capability flags without reading or printing secret values."""
    return {
        "azure_select_available": bool(os.getenv("AZURE_SQL_SERVER") and os.getenv("AZURE_SQL_DATABASE")),
        "ai_available": bool(os.getenv("OPENAI_API_KEY")) if config.get("model", {}).get("enabled") else False,
        "production_write_enabled": False,
        "agent_reach_enabled": bool(config.get("agent_reach", {}).get("enabled", False)),
    }
