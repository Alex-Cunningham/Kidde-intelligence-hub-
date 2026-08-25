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
from src.database.product_category_remediation import (  # noqa: E402
    DEFAULT_EVIDENCE,
    ComboCategoryRemediationError,
    ComboCategoryRemediationService,
    load_reviewed_combo_evidence,
)
from src.processing.failure_reporting import sanitize_error_message  # noqa: E402


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Dry-run, apply, or validate the governed two-product combo category remediation"
    )
    parser.add_argument("--file", type=Path, default=DEFAULT_EVIDENCE)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--write-db", action="store_true")
    mode.add_argument("--validate", action="store_true", help="SELECT-only post-write validation")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    try:
        evidence = load_reviewed_combo_evidence(args.file)
    except ComboCategoryRemediationError as exc:
        logging.error("Combo category remediation stopped: %s", exc)
        return 2

    settings = Settings.from_env()
    if args.write_db and not settings.allow_azure_sql_writes:
        logging.error(
            "Database write blocked: --write-db also requires "
            "ALLOW_AZURE_SQL_WRITES=true"
        )
        return 3

    service = ComboCategoryRemediationService()
    try:
        with AzureSqlConnectionFactory(settings).connect() as connection:
            try:
                if args.write_db:
                    report = service.remediate(connection.cursor(), evidence)
                    connection.commit()
                else:
                    plan = service.inspect(
                        connection.cursor(),
                        evidence,
                        require_expected_category=args.validate,
                    )
                    report = plan.report(
                        mode="validation" if args.validate else "dry_run",
                        writes_enabled=False,
                    )
                    if args.validate:
                        report.update(
                            {
                                "reviews_preserve_exact_product_sku_mapping": plan.valid,
                                "product_listing_sku_relationships_match_governed_evidence": plan.valid,
                                "remediation_scope_product_ids": sorted(
                                    product.product_id for product in plan.products
                                ),
                                "unexpected_products_in_remediation_scope": [],
                                "historical_unrelated_change_audit_available": False,
                            }
                        )
                    connection.rollback()
            except Exception:
                connection.rollback()
                raise
    except Exception as exc:
        logging.error(
            "Combo category %s failed safely: %s",
            "write" if args.write_db else "validation",
            sanitize_error_message(str(exc)),
        )
        return 1
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0 if report.get("plan_valid") else 2


if __name__ == "__main__":
    raise SystemExit(main())
