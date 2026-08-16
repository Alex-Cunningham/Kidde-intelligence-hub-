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
from src.collectors.kidde import KiddeProductCollector  # noqa: E402
from src.collectors.kidde_discovery import (  # noqa: E402
    KiddeAgentReachDiscovery,
    normalize_kidde_product_url,
)
from src.collectors.lowes import CollectionAccessError  # noqa: E402
from src.database.ingestion import IngestionSummary, ProductIngestionService  # noqa: E402
from src.models.products import CollectedProduct  # noqa: E402
from src.processing.normalization import normalize_product  # noqa: E402


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Collect and normalize canonical Kidde products from Kidde.com"
    )
    parser.add_argument("--max-products", type=int, default=10)
    inputs = parser.add_mutually_exclusive_group()
    inputs.add_argument("--input-file", type=Path, help="Replay previously collected JSON")
    inputs.add_argument("--url-file", type=Path, help="Use reviewed Kidde product URLs")
    parser.add_argument(
        "--use-agent-reach-discovery",
        action="store_true",
        help="Add optional Agent Reach/Exa discovery after public Kidde strategies",
    )
    parser.add_argument("--output", type=Path, help="Write normalized dry-run JSON")
    parser.add_argument(
        "--write-db",
        action="store_true",
        help="Write to Azure SQL; also requires ALLOW_AZURE_SQL_WRITES=true",
    )
    parser.add_argument("--verbose", action="store_true")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    if args.max_products < 1:
        raise SystemExit("--max-products must be at least 1")
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    settings = Settings.from_env()
    if args.write_db and not settings.allow_azure_sql_writes:
        logging.error(
            "Database write blocked: --write-db also requires ALLOW_AZURE_SQL_WRITES=true"
        )
        return 3

    discovery = (
        UrlFileDiscovery(args.url_file, normalize_kidde_product_url)
        if args.url_file
        else None
    )
    additions = [KiddeAgentReachDiscovery()] if args.use_agent_reach_discovery else []
    collector = KiddeProductCollector(
        settings, additional_discovery_strategies=additions, discovery=discovery
    )

    if args.write_db and not args.input_file:
        try:
            summary = ProductIngestionService(settings).collect_and_ingest(
                collector, max_products=args.max_products
            )
        except Exception as exc:
            logging.error("Kidde collection/ingestion failed: %s", exc)
            return 2
        _log_summary(summary)
        return 0 if summary.status == "succeeded" else 1

    try:
        if args.input_file:
            payload = json.loads(args.input_file.read_text(encoding="utf-8"))
            if not isinstance(payload, list):
                raise ValueError("input snapshot must contain a JSON array")
            collected = [CollectedProduct.model_validate(item) for item in payload]
        else:
            collected = list(collector.collect(max_products=args.max_products))
    except (CollectionAccessError, OSError, json.JSONDecodeError, ValueError) as exc:
        logging.error("Kidde collection stopped safely: %s", exc)
        return 2
    if not collected:
        logging.error("Collection produced no valid Kidde products; Azure SQL was not contacted")
        return 2

    normalized = [normalize_product(item) for item in collected]
    rendered = json.dumps(
        [item.model_dump(mode="json") for item in normalized], ensure_ascii=False, indent=2
    )
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered + "\n", encoding="utf-8")
        logging.info("Wrote %d normalized Kidde records to %s", len(normalized), args.output)
    else:
        print(rendered)

    review_count = sum(item.requires_manual_review for item in normalized)
    family_count = sum(item.product_family_name is not None for item in normalized)
    logging.info(
        "Normalized %d Kidde products; %d family-mapped; %d require manual review",
        len(normalized), family_count, review_count,
    )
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
        summary.collection_run_id, summary.status,
        summary.records_succeeded, summary.records_failed,
    )


if __name__ == "__main__":
    raise SystemExit(main())
