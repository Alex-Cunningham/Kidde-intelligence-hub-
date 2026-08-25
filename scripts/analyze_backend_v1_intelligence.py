from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Sequence

from src.intelligence.backend_v1 import analyze_file


DEFAULT_INPUT = Path("exports/preliminary_findings_2026-08-22.json")
DEFAULT_OUTPUT = Path("exports/backend_v1_intelligence_2026-08-24.json")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Run deterministic Backend V1 intelligence analysis locally.")
    parser.add_argument("--input", type=Path, default=DEFAULT_INPUT)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    result = analyze_file(args.input, args.output)
    print(
        json.dumps(
            {
                "input": str(args.input),
                "output": str(args.output),
                "reviews_analyzed": result["evidence_population"]["captured_review_count"],
                "metrics_created_locally": len(result["calculated_metrics"]),
                "signals_created_locally": len(result["intelligence_signals"]),
                "azure_contacted": False,
                "writes_enabled": False,
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
