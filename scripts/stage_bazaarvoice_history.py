#!/usr/bin/env python3
"""Stage supplied Bazaarvoice CSVs locally; never connects to Azure."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.processing.bazaarvoice_staging.stage import stage, verify  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--native", type=Path, action="append", default=[])
    parser.add_argument("--network", type=Path, action="append", default=[])
    parser.add_argument("--catalog", type=Path, required=True)
    parser.add_argument("--output-root", type=Path, required=True)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--expected-network-chunk", action="append", default=[],
                        help="Expected filename; absence is reported, never filled in")
    parser.add_argument("--benchmark", type=Path, default=ROOT / "data/templates/august_2026_rr_benchmark.json")
    args = parser.parse_args()
    manifest = stage(native_paths=args.native, network_paths=args.network, catalog_path=args.catalog,
                     output_root=args.output_root, run_id=args.run_id,
                     expected_network_chunks=args.expected_network_chunk, benchmark_path=args.benchmark)
    run_dir = args.output_root / args.run_id
    print(json.dumps({"run_dir": str(run_dir), "manifest": manifest,
                      "hash_verification_passed": verify(run_dir)}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
