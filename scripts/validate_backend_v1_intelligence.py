#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from config.settings import Settings  # noqa: E402
from src.database.connection import AzureSqlConnectionFactory  # noqa: E402
from src.intelligence.validation import DATASET_ORIGIN, validate_dataset_scope  # noqa: E402
from src.processing.failure_reporting import sanitize_error_message  # noqa: E402


DEFAULT_EXPORT = Path("exports/backend_v1_intelligence_2026-08-24.json")


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Validate one Backend V1 evidence population using SELECT-only Azure queries"
    )
    parser.add_argument("--file", type=Path, default=DEFAULT_EXPORT)
    parser.add_argument("--dataset-origin", default=DATASET_ORIGIN)
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    try:
        output = json.loads(args.file.read_text(encoding="utf-8"))
        with AzureSqlConnectionFactory(Settings.from_env()).connect() as connection:
            try:
                report = validate_dataset_scope(
                    connection.cursor(), output, dataset_origin=args.dataset_origin
                )
            finally:
                connection.rollback()
    except Exception as exc:
        logging.error(
            "Dataset-scoped intelligence validation failed: %s",
            sanitize_error_message(str(exc)),
        )
        return 1
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0 if report["validation_passed"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
