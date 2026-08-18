#!/usr/bin/env python3
from __future__ import annotations

import argparse
import logging
import sys
from datetime import datetime, timezone
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from config.settings import Settings  # noqa: E402
from src.auditing.kidde_catalog import (  # noqa: E402
    build_audit_report,
    build_manifest,
    load_manifest,
    write_json_atomic,
)
from src.collectors.kidde import KiddeProductCollector  # noqa: E402
from src.collectors.kidde_discovery import (  # noqa: E402
    KiddeAgentReachDiscovery,
    KiddeUnifiedCatalogDiscovery,
)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Audit the public Kidde catalog without contacting Azure SQL"
    )
    parser.add_argument(
        "--manifest",
        type=Path,
        default=Path("data/manifests/kidde_product_manifest.json"),
    )
    parser.add_argument(
        "--output", type=Path, default=Path("exports/kidde_catalog_audit.json")
    )
    parser.add_argument(
        "--reviewed-url-file", type=Path, default=Path("config/kidde_product_urls.txt")
    )
    parser.add_argument("--max-pages-per-category", type=int, default=10)
    parser.add_argument("--max-sitemaps", type=int, default=25)
    parser.add_argument(
        "--max-parse-products",
        type=int,
        help="Optional controlled-run parse cap; discovery itself is still exhaustive",
    )
    parser.add_argument("--low-category-threshold", type=int, default=2)
    parser.add_argument(
        "--use-agent-reach-discovery",
        action="store_true",
        help="Also union the already-supported optional Agent Reach/Exa results",
    )
    parser.add_argument("--verbose", action="store_true")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    for name in ("max_pages_per_category", "max_sitemaps", "low_category_threshold"):
        if getattr(args, name) < 1:
            raise SystemExit(f"--{name.replace('_', '-')} must be at least 1")
    if args.max_parse_products is not None and args.max_parse_products < 1:
        raise SystemExit("--max-parse-products must be at least 1")

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    settings = Settings.from_env()
    collector = KiddeProductCollector(settings)
    additions = [KiddeAgentReachDiscovery()] if args.use_agent_reach_discovery else []
    run_time = datetime.now(timezone.utc)
    discovery = KiddeUnifiedCatalogDiscovery(
        fetch=collector._fetch,
        reviewed_url_file=args.reviewed_url_file,
        additional_strategies=additions,
        max_pages_per_category=args.max_pages_per_category,
        max_sitemaps=args.max_sitemaps,
        clock=lambda: run_time,
    ).discover(max_products=args.max_parse_products)

    if not discovery.urls:
        logging.error("No valid Kidde product URLs were discovered; Azure SQL was not contacted")
        return 2
    try:
        previous = load_manifest(args.manifest)
    except (OSError, ValueError) as exc:
        logging.error("Could not read prior manifest safely: %s", exc)
        return 2

    observed_at = run_time.isoformat().replace("+00:00", "Z")
    manifest = build_manifest(
        discovery,
        collector._fetch,
        previous_manifest=previous,
        observed_at=observed_at,
        max_parse_products=args.max_parse_products,
    )
    report = build_audit_report(
        discovery,
        manifest,
        previous_manifest=previous,
        low_category_threshold=args.low_category_threshold,
    )
    write_json_atomic(args.manifest, manifest)
    write_json_atomic(args.output, report)

    logging.info(
        "Audited %d unique URLs: %d parsed, %d failed, %d not attempted",
        report["discovery"]["total_unique_urls"],
        report["parsing"]["successful_parses"],
        report["parsing"]["failed_parses"],
        report["parsing"]["not_attempted_parses"],
    )
    logging.info("Wrote manifest to %s and audit report to %s", args.manifest, args.output)
    logging.info("Dry run complete; Azure SQL was not contacted")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
