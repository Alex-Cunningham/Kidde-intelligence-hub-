#!/usr/bin/env python3
"""Validate and transform one locked weekly browser handoff; never writes Azure."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.processing.weekly_source import (  # noqa: E402
    WeeklySourceProcessingError, process_weekly_source,
)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--contract", type=Path, required=True)
    args = parser.parse_args()
    try:
        result = process_weekly_source(args.contract)
        print(json.dumps(result, indent=2, default=str))
        return 0
    except (WeeklySourceProcessingError, OSError, ValueError, json.JSONDecodeError) as exc:
        print(json.dumps({"validation_passed": False, "error": str(exc),
                          "azure_contacted": False, "writes_enabled": False}, indent=2))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
