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
from src.collectors.discovery import UrlFileDiscovery  # noqa: E402
from src.collectors.lowes import CollectionAccessError, LowesFirstAlertCollector  # noqa: E402
from src.collectors.lowes_discovery import (  # noqa: E402
    AgentReachExaDiscovery,
    normalize_lowes_product_url,
)
from src.database.ingestion import IngestionSummary, ProductIngestionService  # noqa: E402
from src.models.products import CollectedProduct  # noqa: E402
from src.processing.normalization import normalize_product  # noqa: E402


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Collect and normalize First Alert products from Lowe's")
    parser.add_argument("--max-products", type=int, default=10, help="Conservative maximum (default: 10)")
    input_group = parser.add_mutually_exclusive_group()
    input_group.add_argument(
        "--input-file", type=Path, help="Read previously collected JSON instead of contacting Lowe's"
    )
    input_group.add_argument(
        "--url-file",
        type=Path,
        help="Fallback file containing public Lowe's /pd/ URLs, one per line",
    )
    parser.add_argument(
        "--use-exa-discovery",
        action="store_true",
        help="Use Agent Reach's Exa/mcporter backend as an optional fallback when available",
    )
    parser.add_argument("--output", type=Path, help="Write normalized dry-run JSON to this local file")
    parser.add_argument(
        "--write-db",
        action="store_true",
        help="Write to Azure SQL; also requires ALLOW_AZURE_SQL_WRITES=true",
    )
    parser.add_argument("--verbose", action="store_true")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    if args.max_products < 1:
        raise SystemExit("--max-products must be at least 1")
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    settings = Settings.from_env()
    if args.write_db and not settings.allow_azure_sql_writes:
        logging.error(
            "Database write blocked: set ALLOW_AZURE_SQL_WRITES=true only after approving the dry run"
        )
        return 3
    additional_discovery = []
    if args.use_exa_discovery:
        additional_discovery.append(AgentReachExaDiscovery())
    if args.url_file:
        additional_discovery.append(UrlFileDiscovery(args.url_file, normalize_lowes_product_url))
    collector = LowesFirstAlertCollector(
        settings, additional_discovery_strategies=additional_discovery
    )

    if args.write_db and not args.input_file:
        try:
            summary = ProductIngestionService(settings).collect_and_ingest(
                collector, max_products=args.max_products
            )
        except Exception as exc:
            logging.error("Live collection/ingestion failed: %s", exc)
            return 2
        _log_summary(summary)
        return 0 if summary.status == "succeeded" else 1

    try:
        if args.input_file:
            payload = json.loads(args.input_file.read_text(encoding="utf-8"))
            collected = [CollectedProduct.model_validate(item) for item in payload]
        else:
            collected = list(collector.collect(max_products=args.max_products))
    except (CollectionAccessError, OSError, json.JSONDecodeError, ValueError) as exc:
        logging.error("Collection stopped safely: %s", exc)
        return 2
    if not collected:
        logging.error("Collection produced no valid First Alert products; stopping without database access")
        return 2

    normalized = [normalize_product(item) for item in collected]
    rendered = json.dumps(
        [item.model_dump(mode="json") for item in normalized], ensure_ascii=False, indent=2
    )
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered + "\n", encoding="utf-8")
        logging.info("Wrote %d normalized records to %s", len(normalized), args.output)
    else:
        print(rendered)

    review_count = sum(item.requires_manual_review for item in normalized)
    logging.info("Normalized %d products; %d require manual review", len(normalized), review_count)

    if not args.write_db:
        logging.info("Dry run complete; Azure SQL was not contacted")
        return 0

    try:
        summary = ProductIngestionService(settings).ingest(collector, normalized)
    except (PermissionError, ValueError) as exc:
        logging.error("Database write blocked: %s", exc)
        return 3
    _log_summary(summary)
    return 0 if summary.status == "succeeded" else 1


def _log_summary(summary: IngestionSummary) -> None:
    logging.info(
        "Collection run %d finished: %s (%d succeeded, %d failed)",
        summary.collection_run_id,
        summary.status,
        summary.records_succeeded,
        summary.records_failed,
    )


if __name__ == "__main__":
    raise SystemExit(main())
