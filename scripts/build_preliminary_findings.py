from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.intelligence.preliminary_findings import analyze_panel  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="Build the traceable Preliminary Findings export")
    parser.add_argument("--input", type=Path, default=Path("data/manual/preliminary_findings_panel.json"))
    parser.add_argument("--output", type=Path, default=Path("exports/preliminary_findings_2026-08-22.json"))
    args = parser.parse_args()

    panel = json.loads(args.input.read_text(encoding="utf-8"))
    export = analyze_panel(panel)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(export, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(
        json.dumps(
            {
                "output": str(args.output),
                "products": export["dataset_coverage"]["product_count"],
                "reviews": export["dataset_coverage"]["captured_review_count"],
            }
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
