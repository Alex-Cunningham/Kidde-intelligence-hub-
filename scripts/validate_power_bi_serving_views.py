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
from src.database.power_bi_serving_validation import (  # noqa: E402
    MIGRATION_006,
    validate_live_serving_views,
    validate_serving_sql_file,
)
from src.processing.failure_reporting import sanitize_error_message  # noqa: E402


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Validate the Power BI V1 SQL serving contract")
    parser.add_argument("--file", type=Path, default=MIGRATION_006)
    parser.add_argument(
        "--offline",
        action="store_true",
        help="Validate migration structure without contacting Azure",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    structural = validate_serving_sql_file(args.file)
    if args.offline or not structural.passed:
        report = {
            "mode": "offline",
            "structural_validation_passed": structural.passed,
            "views": list(structural.view_names),
            "issues": list(structural.issues),
            "azure_contacted": False,
            "writes_enabled": False,
        }
        print(json.dumps(report, indent=2))
        return 0 if structural.passed else 2
    try:
        with AzureSqlConnectionFactory(Settings.from_env()).connect() as connection:
            try:
                report = validate_live_serving_views(connection.cursor())
            finally:
                connection.rollback()
    except Exception as exc:
        logging.error("Power BI serving validation failed: %s", sanitize_error_message(str(exc)))
        return 1
    report["structural_validation_passed"] = True
    report["azure_contacted"] = True
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0 if report["validation_passed"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
