#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import logging
import sys
from dataclasses import dataclass
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from config.settings import Settings  # noqa: E402
from src.database.ingestion import ProductIngestionService  # noqa: E402
from src.processing.fixture_loader import (  # noqa: E402
    FixtureLoadError,
    FixtureRecordRejection,
    load_product_fixture_batch,
)
from src.processing.ingestion_preview import build_batch_ingestion_preview  # noqa: E402
from src.processing.normalization import normalize_product  # noqa: E402


@dataclass(frozen=True)
class FixtureRunSource:
    source_name: str = "Lowe's"
    brand_name: str = "First Alert"
    collector_name: str = "lowes_first_alert_manual_fixture"
    collector_version: str = "0.1.0"


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Validate and optionally ingest reviewed Lowe's First Alert fixture data"
    )
    parser.add_argument("--file", type=Path, required=True, help="Fixture JSON file")
    parser.add_argument(
        "--write-db",
        action="store_true",
        help="Write through the existing Azure SQL ingestion service; also requires ALLOW_AZURE_SQL_WRITES=true",
    )
    parser.add_argument("--verbose", action="store_true")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    try:
        loaded = load_product_fixture_batch(args.file)
    except FixtureLoadError as exc:
        logging.error("Fixture import stopped safely: %s", exc)
        return 2

    normalized = []
    rejections = list(loaded.rejected_records)
    for product in loaded.products:
        record_index = int(product.raw_metadata.get("fixture_record_index", 0))
        try:
            normalized.append(normalize_product(product))
        except Exception as exc:
            rejections.append(FixtureRecordRejection(record_index, f"normalization failed: {exc}"))

    preview = build_batch_ingestion_preview(normalized, loaded.input_records, rejections)
    preview["mode"] = "azure_write" if args.write_db else "dry_run"
    print(json.dumps(preview, ensure_ascii=False, indent=2))

    if not args.write_db:
        logging.info("Dry run complete; Azure SQL was not contacted")
        return 0

    settings = Settings.from_env()
    if not settings.allow_azure_sql_writes:
        logging.error(
            "Database write blocked: --write-db also requires ALLOW_AZURE_SQL_WRITES=true"
        )
        return 3
    try:
        summary = ProductIngestionService(settings).ingest(
            FixtureRunSource(),
            normalized,
            rejected_records=len(rejections),
            rejection_errors=[
                f"fixture record {item.record_index}: {item.error}" for item in rejections
            ],
        )
    except Exception as exc:
        logging.error("Fixture ingestion failed: %s", exc)
        return 1
    logging.info(
        "Collection run %d finished: %s (%d succeeded, %d failed)",
        summary.collection_run_id,
        summary.status,
        summary.records_succeeded,
        summary.records_failed,
    )
    return 0 if summary.status == "succeeded" else 1


if __name__ == "__main__":
    raise SystemExit(main())
