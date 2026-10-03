#!/usr/bin/env python3
"""Build safe monthly planning metadata; never collects or stages review files."""
import argparse
from datetime import date
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.processing.bazaarvoice_staging.history_plan import build_plan, canonical_bytes

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--as-of", type=date.fromisoformat, required=True)
    parser.add_argument("--runs-root", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.output.write_bytes(canonical_bytes(build_plan(as_of=args.as_of, runs_root=args.runs_root)))
