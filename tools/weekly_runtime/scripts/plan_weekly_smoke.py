#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.weekly_agents.routing import build_smoke_matrix, load_routing  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", type=Path, default=ROOT / "config/weekly_smoke.yaml")
    parser.add_argument("--source", default="all")
    parser.add_argument("--runner-class", default="configured")
    args = parser.parse_args()
    matrix = build_smoke_matrix(load_routing(args.config), source=args.source,
                                runner_class=args.runner_class)
    encoded = json.dumps(matrix, separators=(",", ":"))
    print(encoded)
    target = os.getenv("GITHUB_OUTPUT")
    if target:
        with Path(target).open("a", encoding="utf-8") as handle:
            handle.write(f"matrix={encoded}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
