#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path


DISPLAY = {"walmart_us": "Walmart", "home_depot_us": "Home Depot", "lowes_us": "Lowe's"}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--artifacts", type=Path, required=True)
    parser.add_argument("--source-scope", default="all")
    args = parser.parse_args()
    results = {}
    for path in args.artifacts.rglob("smoke_result.json"):
        payload = json.loads(path.read_text())
        results[payload["source_key"]] = payload
    rows = ["# Weekly source cloud smoke", ""]
    ordered = ("walmart_us", "home_depot_us", "lowes_us")
    selected = ordered if args.source_scope == "all" else (args.source_scope,)
    for source in selected:
        result = results.get(source)
        color = result["color"] if result else "RED"
        reason = result["reason"] if result else "smoke artifact missing"
        rows.append(f"- {DISPLAY[source]}: **{color}** — {reason}")
    if args.source_scope == "all":
        walmart = results.get("walmart_us", {}).get("color")
        home_depot = results.get("home_depot_us", {}).get("color")
        lowes = results.get("lowes_us", {}).get("color")
        promotion = walmart == home_depot == "GREEN" and lowes in {"GREEN", "YELLOW"}
    else:
        color = results.get(args.source_scope, {}).get("color")
        promotion = color == "GREEN" or (args.source_scope == "lowes_us" and color == "YELLOW")
    rows.extend(["", f"Promotion rule: **{'PASS' if promotion else 'FAIL'}**", "",
                 "Monday schedule: **DISABLED**", ""])
    text = "\n".join(rows)
    print(text)
    summary = os.getenv("GITHUB_STEP_SUMMARY")
    if summary:
        with Path(summary).open("a", encoding="utf-8") as handle:
            handle.write(text)
    return 0 if promotion else 3


if __name__ == "__main__":
    raise SystemExit(main())
