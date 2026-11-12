#!/usr/bin/env python3
"""Index archived per-run weekly history artifacts without modifying a run."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.orchestration.weekly import sha256_file  # noqa: E402
from src.weekly_agents.operating import atomic_json  # noqa: E402


def build_index(archive_root: Path) -> dict:
    runs = []
    seen = set()
    for path in sorted(archive_root.glob("*/run_history.json")):
        record = json.loads(path.read_text(encoding="utf-8"))
        run_id = record["run_id"]
        if run_id in seen:
            raise ValueError(f"duplicate run ID in archive: {run_id}")
        seen.add(run_id)
        runs.append({"run_id": run_id, "week": record["week"], "status": record["status"],
                     "source_statuses": record["source_statuses"],
                     "history_path": str(path.resolve()), "history_sha256": sha256_file(path)})
    return {"schema_version": "1.0.0", "runs": runs}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--archive-root", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    atomic_json(args.output, build_index(args.archive_root))
    print(args.output)


if __name__ == "__main__":
    main()
