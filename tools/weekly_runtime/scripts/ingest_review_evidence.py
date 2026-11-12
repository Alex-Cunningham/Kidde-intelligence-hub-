#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import logging
import sys
from dataclasses import asdict
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from config.settings import Settings  # noqa: E402
from src.database.review_ingestion import (  # noqa: E402
    GovernedDestinationListingIdentity,
    ReviewEvidenceIngestionService,
)
from src.processing.review_evidence_loader import (  # noqa: E402
    ReviewEvidenceLoadError,
    build_review_evidence_preview,
    load_review_evidence,
)


DEFAULT_EVIDENCE = Path("exports/preliminary_findings_2026-08-22.json")


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Validate and optionally ingest reviewed individual-review evidence"
    )
    parser.add_argument(
        "--file",
        type=Path,
        default=DEFAULT_EVIDENCE,
        help=f"Reviewed evidence export (default: {DEFAULT_EVIDENCE})",
    )
    parser.add_argument(
        "--write-db",
        action="store_true",
        help=(
            "Write through the governed Azure SQL review service; also requires "
            "ALLOW_AZURE_SQL_WRITES=true"
        ),
    )
    parser.add_argument("--verbose", action="store_true")
    parser.add_argument(
        "--listing-manifest",
        type=Path,
        help="Governed retailer target manifest required for destination-neutral review batches",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    try:
        loaded = load_review_evidence(args.file)
    except ReviewEvidenceLoadError as exc:
        logging.error("Review evidence ingestion stopped safely: %s", exc)
        return 2

    settings = Settings.from_env()
    preview = build_review_evidence_preview(
        loaded,
        write_requested=args.write_db,
        environment_writes_enabled=settings.allow_azure_sql_writes,
    )
    print(json.dumps(preview, ensure_ascii=False, indent=2))

    if not args.write_db:
        logging.info("Dry run complete; Azure SQL was not contacted")
        return 0
    if not settings.allow_azure_sql_writes:
        logging.error(
            "Database write blocked: --write-db also requires ALLOW_AZURE_SQL_WRITES=true"
        )
        return 3
    if loaded.rejected_records:
        logging.error(
            "Database write blocked: reviewed evidence contains %d invalid records",
            len(loaded.rejected_records),
        )
        return 2
    try:
        destination_listings = None
        if loaded.governed_batch is not None:
            if args.listing_manifest is None:
                raise ValueError(
                    "governed review persistence requires --listing-manifest so destination identity cannot be inferred from review attribution"
                )
            payload = json.loads(args.listing_manifest.read_text(encoding="utf-8"))
            destination_listings = {
                _retailer_item_id(row): GovernedDestinationListingIdentity(
                    retailer_item_id=_retailer_item_id(row),
                    listing_url=str(row.get("product_url") or row["manufacturer_identifiers"][0]["provenance_url"]),
                    listing_title=str(row["product_name"]),
                    brand_name=str(row["brand_name"]),
                    canonical_product_sku_id=int(row["canonical_product_sku_id"]),
                )
                for row in payload["targets"]
            }
        summary = ReviewEvidenceIngestionService(settings).ingest(
            loaded.reviews,
            batch_key=loaded.batch_key,
            collector_version="2.0.0" if loaded.collection_method != "legacy_import" else "1.0.0-compat",
            governed_batch=loaded.governed_batch,
            destination_listings=destination_listings,
        )
    except Exception as exc:
        logging.error("Review evidence ingestion failed: %s", exc)
        return 1
    print(json.dumps({"ingestion_summary": asdict(summary)}, ensure_ascii=False, indent=2))
    return 0 if summary.records_failed == 0 else 1


def _retailer_item_id(row: dict) -> str:
    value = row.get("item_id") or row.get("internet_id") or row.get("lowes_item_id")
    if value is None or not str(value).strip():
        raise ValueError("governed listing target is missing retailer item identity")
    return str(value)


if __name__ == "__main__":
    raise SystemExit(main())
