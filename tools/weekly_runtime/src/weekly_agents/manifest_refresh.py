"""Propose a bounded refresh of approved targets without expanding the universe."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from src.orchestration.weekly import canonical_sha256, sha256_file


TARGET_KEYS = {"walmart_us": "item_id", "home_depot_us": "internet_id",
               "lowes_us": "lowes_product_id"}


def proposal(current_path: Path, candidate_path: Path, *, max_pages_per_target: int) -> dict[str, Any]:
    current = json.loads(current_path.read_text(encoding="utf-8"))
    candidate = json.loads(candidate_path.read_text(encoding="utf-8"))
    source = current.get("source_key")
    if source not in TARGET_KEYS or candidate.get("source_key") != source:
        raise ValueError("manifest source is missing or changed")
    key = TARGET_KEYS[source]
    for path, payload in ((current_path, current), (candidate_path, candidate)):
        digest = payload.get("content_sha256")
        if digest != canonical_sha256({name: value for name, value in payload.items() if name != "content_sha256"}):
            raise ValueError(f"manifest content hash invalid: {path}")
    before = {str(row[key]): row for row in current["targets"]}
    after = {str(row[key]): row for row in candidate["targets"]}
    if len(before) != len(current["targets"]) or len(after) != len(candidate["targets"]):
        raise ValueError("duplicate target identity")
    additions = sorted(after.keys() - before.keys())
    if additions:
        raise ValueError(f"new-target discovery requires explicit review: {additions}")
    if max_pages_per_target < 1 or max_pages_per_target > int(current["limits"]["max_pages_per_target"]):
        raise ValueError("pagination limit exceeds governed manifest")
    return {"schema_version": "1.0.0", "kind": "existing_target_refresh_proposal",
            "source_key": source, "current_manifest": str(current_path.resolve()),
            "current_sha256": sha256_file(current_path), "candidate_manifest": str(candidate_path.resolve()),
            "candidate_sha256": sha256_file(candidate_path), "retained_ids": sorted(after),
            "removed_ids": sorted(before.keys() - after.keys()),
            "changed_ids": sorted(identity for identity in before.keys() & after.keys()
                                  if before[identity] != after[identity]),
            "max_pages_per_target": max_pages_per_target, "approved": False,
            "requires_review": True}
