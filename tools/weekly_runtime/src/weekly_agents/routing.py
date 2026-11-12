from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml


SUPPORTED_RUNNER_CLASSES = {"github_hosted", "persistent_browser"}


class RunnerRoutingError(ValueError):
    pass


def load_routing(path: Path) -> dict[str, Any]:
    payload = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict) or payload.get("schema_version") != "1.0.0":
        raise RunnerRoutingError("unsupported smoke routing configuration")
    if payload.get("schedule_enabled") is not False:
        raise RunnerRoutingError("smoke routing requires schedule_enabled=false")
    classes = payload.get("runner_classes", {})
    if set(classes) != SUPPORTED_RUNNER_CLASSES:
        raise RunnerRoutingError("runner class set differs from the approved contract")
    expected = {
        "github_hosted": ["ubuntu-latest"],
        "persistent_browser": ["self-hosted", "kidde-browser"],
    }
    for name, labels in expected.items():
        if classes.get(name, {}).get("labels") != labels:
            raise RunnerRoutingError(f"{name}: runner labels differ from approved routing")
    for source, row in payload.get("sources", {}).items():
        if row.get("runner_class") not in SUPPORTED_RUNNER_CLASSES:
            raise RunnerRoutingError(f"{source}: unsupported runner class")
        if Path(str(row.get("manifest", ""))).is_absolute():
            raise RunnerRoutingError(f"{source}: manifest path must be repository-relative")
    return payload


def build_smoke_matrix(config: dict[str, Any], *, source: str = "all",
                       runner_class: str = "configured") -> dict[str, list[dict[str, Any]]]:
    sources = config["sources"]
    if source != "all" and source not in sources:
        raise RunnerRoutingError(f"unsupported source: {source}")
    if runner_class != "configured" and runner_class not in SUPPORTED_RUNNER_CLASSES:
        raise RunnerRoutingError(f"unsupported runner class: {runner_class}")
    selected = sources if source == "all" else {source: sources[source]}
    include = []
    for source_key, row in selected.items():
        selected_class = row["runner_class"] if runner_class == "configured" else runner_class
        include.append({
            "source": source_key,
            "runner_class": selected_class,
            "runs_on": config["runner_classes"][selected_class]["labels"],
            "manifest": row["manifest"],
        })
    return {"include": include}

