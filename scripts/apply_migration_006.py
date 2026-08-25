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
    validate_serving_sql_file,
)
from src.processing.failure_reporting import sanitize_error_message  # noqa: E402


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Validate and optionally apply Power BI serving migration 006"
    )
    parser.add_argument("--file", type=Path, default=MIGRATION_006)
    parser.add_argument("--write-db", action="store_true")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    validation = validate_serving_sql_file(args.file)
    if not validation.passed:
        logging.error("Migration 006 structural validation failed: %s", validation.issues)
        return 2
    if not args.write_db:
        print(
            json.dumps(
                {
                    "migration": str(args.file),
                    "structural_validation_passed": True,
                    "azure_contacted": False,
                    "writes_enabled": False,
                },
                indent=2,
            )
        )
        return 0
    settings = Settings.from_env()
    if not settings.allow_azure_sql_writes:
        logging.error(
            "Database write blocked: --write-db also requires "
            "ALLOW_AZURE_SQL_WRITES=true"
        )
        return 3
    try:
        with AzureSqlConnectionFactory(settings).connect() as connection:
            try:
                sql = args.file.read_text(encoding="utf-8")
                connection.cursor().execute(sql)
                connection.commit()
            except Exception:
                connection.rollback()
                raise
    except Exception as exc:
        logging.error("Migration 006 failed and rolled back: %s", sanitize_error_message(str(exc)))
        return 1
    print(
        json.dumps(
            {
                "migration": str(args.file),
                "structural_validation_passed": True,
                "azure_contacted": True,
                "writes_enabled": True,
                "committed": True,
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
