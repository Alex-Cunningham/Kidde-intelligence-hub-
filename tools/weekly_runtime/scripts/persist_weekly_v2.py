#!/usr/bin/env python3
"""Persist one preflighted weekly V2 manifest behind an immutable scope lock."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from config.settings import Settings  # noqa: E402
from src.intelligence.portfolio_persistence_v2 import (  # noqa: E402
    PortfolioPersistenceRunner, persistence_manifest_from_jsonable,
)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--authorization-lock", type=Path, required=True)
    parser.add_argument("--persist-v2", action="store_true")
    args = parser.parse_args()
    lock = json.loads(args.authorization_lock.read_text(encoding="utf-8"))
    manifest_bytes = args.manifest.read_bytes()
    if not args.persist_v2 or os.getenv("ALLOW_AZURE_SQL_WRITES", "").lower() != "true":
        print(json.dumps({"committed": False, "error": "both V2 write gates are required"}, indent=2)); return 3
    if lock.get("approved") is not True:
        print(json.dumps({"committed": False, "error": "authorization lock is not approved"}, indent=2)); return 3
    if lock.get("persistence_manifest_sha256") != hashlib.sha256(manifest_bytes).hexdigest():
        print(json.dumps({"committed": False, "error": "persistence manifest hash mismatch"}, indent=2)); return 2
    rows = json.loads(manifest_bytes)
    items = persistence_manifest_from_jsonable(rows)
    runner = PortfolioPersistenceRunner(Settings.from_env())
    preflight = runner.read_only_preflight(items)
    allowed = lock["allowed_scope"]
    if (preflight.create_count != int(allowed["creates"]) or preflight.reuse_count != int(allowed["reuses"])
            or preflight.conflicts or preflight.entity_counts != allowed.get("entity_counts", {})):
        print(json.dumps({"committed": False, "error": "final V2 preflight differs from authorization"}, indent=2)); return 2
    summary = runner.persist(items)
    print(json.dumps({"committed": True, "created": summary.created, "reused": summary.reused,
                      "entity_counts": summary.entity_counts}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
