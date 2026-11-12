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

from src.weekly_agents.smoke import (  # noqa: E402
    AccessRestricted,
    SmokeCapture,
    SmokeDiagnosticError,
    playwright_capture,
    run_source_smoke,
)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run one profile-free governed source smoke")
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    retries = 0

    def bounded_capture(manifest, target):
        nonlocal retries
        try:
            return playwright_capture(manifest, target)
        except AccessRestricted:
            raise
        except SmokeDiagnosticError as first:
            if not first.retryable:
                raise
            retries = 1
            result = playwright_capture(manifest, target)
            return SmokeCapture(
                identity=result.identity, before_rows=result.before_rows,
                after_rows=result.after_rows, before_raw=result.before_raw,
                after_raw=result.after_raw, continuation=result.continuation,
                limitations=[*result.limitations, "one bounded transient retry was required"],
                browser_retries=1,
            )
        except Exception as first:
            text = str(first).casefold()
            if not any(marker in text for marker in ("timeout", "temporarily unavailable", "connection reset")):
                raise
            retries = 1
            result = playwright_capture(manifest, target)
            return SmokeCapture(
                identity=result.identity, before_rows=result.before_rows,
                after_rows=result.after_rows, before_raw=result.before_raw,
                after_raw=result.after_raw, continuation=result.continuation,
                limitations=[*result.limitations, "one bounded transient retry was required"],
                browser_retries=1,
            )

    result = run_source_smoke(args.manifest.resolve(), args.output.resolve(), ROOT, bounded_capture)
    line = f"{result['source_key']}: {result['color']} — {result['reason']}"
    print(json.dumps(result, indent=2))
    summary = os.getenv("GITHUB_STEP_SUMMARY")
    if summary:
        with Path(summary).open("a", encoding="utf-8") as handle:
            handle.write(f"## Source smoke\n\n{line}\n")
    return 0 if result["color"] in {"GREEN", "YELLOW"} else 3


if __name__ == "__main__":
    raise SystemExit(main())
