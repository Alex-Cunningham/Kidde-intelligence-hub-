#!/usr/bin/env python3
from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from config.settings import Settings  # noqa: E402
from src.database.connection import AzureSqlConnectionFactory  # noqa: E402


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Test Microsoft Entra connectivity with the read-only query SELECT DB_NAME()"
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    try:
        with AzureSqlConnectionFactory(Settings.from_env()).connect() as connection:
            row = connection.cursor().execute("SELECT DB_NAME()").fetchone()
    except Exception as exc:
        logging.error("Azure SQL connectivity test failed: %s", exc)
        return 1
    if row is None or row[0] is None:
        logging.error("Azure SQL connectivity test returned no database name")
        return 1
    print(f"Connected database: {row[0]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
