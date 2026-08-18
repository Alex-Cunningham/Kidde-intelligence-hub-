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
from src.collectors.kidde import KiddeProductCollector  # noqa: E402
from src.database.ingestion import IngestionRecordResult, ProductIngestionService  # noqa: E402
from src.processing.kidde_catalog_batch import (  # noqa: E402
    CatalogCheckpoint,
    build_preflight_report,
    load_kidde_manifest,
    select_manifest_batch,
)
from src.processing.normalization import normalize_product  # noqa: E402


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Preflight or ingest a resumable batch from the audited Kidde manifest"
    )
    parser.add_argument(
        "--manifest",
        type=Path,
        default=Path("data/manifests/kidde_product_manifest.json"),
    )
    parser.add_argument(
        "--checkpoint",
        type=Path,
        default=Path("data/checkpoints/kidde_catalog_ingestion_checkpoint.json"),
    )
    parser.add_argument("--batch-size", type=int, default=25)
    parser.add_argument("--start-offset", type=int, default=0)
    parser.add_argument("--max-products", type=int)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="Explicitly select preflight mode")
    mode.add_argument(
        "--write-db",
        action="store_true",
        help="Write through ProductIngestionService; also requires ALLOW_AZURE_SQL_WRITES=true",
    )
    checkpoint_mode = parser.add_mutually_exclusive_group()
    checkpoint_mode.add_argument(
        "--ignore-checkpoint",
        action="store_true",
        help="Intentionally attempt selected records even if already successful",
    )
    checkpoint_mode.add_argument(
        "--reset-checkpoint",
        action="store_true",
        help="Explicitly clear all local checkpoint history before selection",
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
        catalog = load_kidde_manifest(args.manifest)
        selection = select_manifest_batch(
            catalog,
            start_offset=args.start_offset,
            batch_size=args.batch_size,
            max_products=args.max_products,
        )
        checkpoint = CatalogCheckpoint(args.checkpoint)
        if args.reset_checkpoint:
            checkpoint.reset()
    except (OSError, json.JSONDecodeError, ValueError) as exc:
        logging.error("Catalog batch stopped safely: %s", exc)
        return 2

    settings = Settings.from_env()
    preflight = build_preflight_report(
        catalog,
        selection,
        checkpoint,
        ignore_checkpoint=args.ignore_checkpoint,
        write_requested=args.write_db,
        environment_writes_enabled=settings.allow_azure_sql_writes,
    )
    print(json.dumps({"phase": "preflight", **preflight}, ensure_ascii=False, indent=2))
    if not args.write_db:
        logging.info("Dry-run preflight complete; Azure SQL was not contacted")
        return 0
    if not settings.allow_azure_sql_writes:
        logging.error(
            "Database write blocked: --write-db also requires ALLOW_AZURE_SQL_WRITES=true"
        )
        return 3

    attempt_urls = set(preflight["attempt_urls"])
    attempt_records = [
        record for record in selection.records if record.eligible and record.url in attempt_urls
    ]
    manifest_rejections = [record for record in selection.records if not record.eligible]
    if not attempt_records:
        final = _final_report(
            selection, preflight, None, 0, 0, len(manifest_rejections), 0, 0
        )
        print(json.dumps({"phase": "result", **final}, ensure_ascii=False, indent=2))
        logging.info("No records required processing; Azure SQL was not contacted")
        return 1 if manifest_rejections else 0

    collector = KiddeProductCollector(settings)
    normalized = []
    collection_failures = 0
    attempted = 0
    not_attempted_after_access_restriction = 0
    rejection_errors = [
        f"manifest offset {record.offset} ({record.url}): {record.rejection_reason}"
        for record in manifest_rejections
    ]
    for record in attempt_records:
        attempted += 1
        try:
            product = collector.collect_url(record.url or "")
            normalized.append(normalize_product(product))
        except Exception as exc:
            collection_failures += 1
            error = f"manifest offset {record.offset} ({record.url}): {exc}"
            rejection_errors.append(error)
            checkpoint.record(
                catalog.identity,
                record.url or f"invalid-offset-{record.offset}",
                "failed",
                model_number=record.model_number,
                manufacturer_sku=record.manufacturer_sku,
            )
            logging.error("Product collection failed without stopping the batch: %s", error)
            if _is_access_restriction(exc):
                not_attempted_after_access_restriction = len(attempt_records) - attempted
                logging.error(
                    "Stopping further public requests after an access restriction; %d records remain retryable",
                    not_attempted_after_access_restriction,
                )
                break

    def record_checkpoint(result: IngestionRecordResult) -> None:
        checkpoint.record(
            catalog.identity,
            result.product.canonical_url,
            result.status,
            model_number=result.product.normalized_model_number,
            manufacturer_sku=result.product.normalized_manufacturer_sku,
            collection_run_id=result.collection_run_id,
            manual_review_action=result.manual_review_action,
        )

    try:
        summary = ProductIngestionService(settings).ingest(
            collector,
            normalized,
            rejected_records=len(manifest_rejections) + collection_failures,
            rejection_errors=rejection_errors,
            on_record_result=record_checkpoint,
        )
    except Exception as exc:
        logging.error("Catalog batch ingestion failed: %s", exc)
        return 1

    final = _final_report(
        selection,
        preflight,
        summary.collection_run_id,
        attempted,
        summary.records_succeeded,
        summary.records_failed,
        summary.manual_review_created,
        summary.manual_review_reused,
        not_attempted_after_access_restriction,
    )
    print(json.dumps({"phase": "result", **final}, ensure_ascii=False, indent=2))
    return 0 if summary.records_failed == 0 else 1


def _final_report(
    selection,
    preflight: dict,
    collection_run_id: int | None,
    attempted: int,
    succeeded: int,
    failed: int,
    manual_review_created: int,
    manual_review_reused: int,
    not_attempted_after_access_restriction: int = 0,
) -> dict:
    skipped = preflight["selection"]["already_checkpointed"]
    if failed:
        state = "retry_current_batch"
        next_offset = selection.start_offset
    elif selection.end_offset >= selection.catalog_size:
        state = "catalog_complete"
        next_offset = None
    else:
        state = "advance"
        next_offset = selection.end_offset
    return {
        "selected_records": len(selection.records),
        "attempted_records": attempted,
        "succeeded": succeeded,
        "failed": failed,
        "skipped_already_completed": skipped,
        "not_attempted_after_access_restriction": not_attempted_after_access_restriction,
        "manual_review_items_created": manual_review_created,
        "manual_review_items_reused": manual_review_reused,
        "start_offset": selection.start_offset,
        "end_offset": selection.end_offset,
        "collection_run_id": collection_run_id,
        "completion_state": state,
        "next_recommended_offset": next_offset,
    }


def _is_access_restriction(exc: Exception) -> bool:
    message = str(exc).casefold()
    return any(
        marker in message
        for marker in ("http 401", "http 403", "http 429", "captcha", "access challenge")
    )


if __name__ == "__main__":
    raise SystemExit(main())
