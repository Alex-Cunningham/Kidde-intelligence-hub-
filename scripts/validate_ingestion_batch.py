#!/usr/bin/env python3
"""Read-only integrity report for the product-ingestion tables in Azure SQL."""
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


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run read-only Azure SQL ingestion checks")
    parser.add_argument("--verbose", action="store_true")
    return parser.parse_args(argv)


def build_integrity_report(cursor) -> dict[str, object]:
    return {
        "products_by_brand": _rows(
            cursor,
            """
            SELECT b.brand_name, COUNT_BIG(*) AS product_count
            FROM dbo.products AS p
            INNER JOIN dbo.brands AS b ON b.brand_id = p.brand_id
            GROUP BY b.brand_name ORDER BY b.brand_name
            """,
            ("brand", "products"),
        ),
        "counts": {
            "skus": _scalar(cursor, "SELECT COUNT_BIG(*) FROM dbo.product_skus"),
            "price_observations": _scalar(cursor, "SELECT COUNT_BIG(*) FROM dbo.price_observations"),
            "rating_review_observations": _scalar(
                cursor, "SELECT COUNT_BIG(*) FROM dbo.rating_review_observations"
            ),
            "collection_runs": _scalar(cursor, "SELECT COUNT_BIG(*) FROM dbo.collection_runs"),
            "unresolved_manual_review_items": _scalar(
                cursor,
                "SELECT COUNT_BIG(*) FROM dbo.manual_review_queue WHERE queue_status IN ('new', 'assigned')",
            ),
        },
        "listings_by_source": _rows(
            cursor,
            """
            SELECT ds.source_name, COUNT_BIG(*) AS listing_count
            FROM dbo.product_listings AS pl
            INNER JOIN dbo.data_sources AS ds ON ds.source_id = pl.source_id
            GROUP BY ds.source_name ORDER BY ds.source_name
            """,
            ("source", "listings"),
        ),
        "duplicate_natural_keys": {
            "products_brand_model": _scalar(
                cursor,
                """
                SELECT COUNT_BIG(*) FROM (
                    SELECT brand_id, UPPER(model_number) AS model_number
                    FROM dbo.products WHERE model_number IS NOT NULL
                    GROUP BY brand_id, UPPER(model_number) HAVING COUNT_BIG(*) > 1
                ) AS duplicates
                """,
            ),
            "skus_gtin": _scalar(
                cursor,
                """
                SELECT COUNT_BIG(*) FROM (
                    SELECT gtin FROM dbo.product_skus WHERE gtin IS NOT NULL
                    GROUP BY gtin HAVING COUNT_BIG(*) > 1
                ) AS duplicates
                """,
            ),
            "skus_product_model": _scalar(
                cursor,
                """
                SELECT COUNT_BIG(*) FROM (
                    SELECT product_id, UPPER(model_number) AS model_number
                    FROM dbo.product_skus WHERE model_number IS NOT NULL
                    GROUP BY product_id, UPPER(model_number) HAVING COUNT_BIG(*) > 1
                ) AS duplicates
                """,
            ),
            "listings_source_product_id": _scalar(
                cursor,
                """
                SELECT COUNT_BIG(*) FROM (
                    SELECT source_id, source_product_id
                    FROM dbo.product_listings WHERE source_product_id IS NOT NULL
                    GROUP BY source_id, source_product_id HAVING COUNT_BIG(*) > 1
                ) AS duplicates
                """,
            ),
        },
        "orphaned_relationships": {
            "listings_without_product": _scalar(
                cursor,
                """SELECT COUNT_BIG(*) FROM dbo.product_listings AS pl
                LEFT JOIN dbo.products AS p ON p.product_id = pl.product_id
                WHERE p.product_id IS NULL""",
            ),
            "skus_without_product": _scalar(
                cursor,
                """SELECT COUNT_BIG(*) FROM dbo.product_skus AS ps
                LEFT JOIN dbo.products AS p ON p.product_id = ps.product_id
                WHERE p.product_id IS NULL""",
            ),
            "prices_without_listing": _scalar(
                cursor,
                """SELECT COUNT_BIG(*) FROM dbo.price_observations AS po
                LEFT JOIN dbo.product_listings AS pl ON pl.listing_id = po.listing_id
                WHERE pl.listing_id IS NULL""",
            ),
            "ratings_without_listing": _scalar(
                cursor,
                """SELECT COUNT_BIG(*) FROM dbo.rating_review_observations AS ro
                LEFT JOIN dbo.product_listings AS pl ON pl.listing_id = ro.listing_id
                WHERE pl.listing_id IS NULL""",
            ),
            "listing_sku_product_mismatches": _scalar(
                cursor,
                """
                SELECT COUNT_BIG(*) FROM dbo.product_listing_skus AS pls
                LEFT JOIN dbo.product_listings AS pl ON pl.listing_id = pls.listing_id
                LEFT JOIN dbo.product_skus AS ps ON ps.product_sku_id = pls.product_sku_id
                WHERE pl.listing_id IS NULL OR ps.product_sku_id IS NULL
                   OR pl.product_id <> pls.product_id OR ps.product_id <> pls.product_id
                """,
            ),
        },
    }


def _scalar(cursor, query: str) -> int:
    return int(cursor.execute(query).fetchone()[0])


def _rows(cursor, query: str, names: tuple[str, str]) -> list[dict[str, object]]:
    return [{names[0]: str(row[0]), names[1]: int(row[1])} for row in cursor.execute(query).fetchall()]


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO)
    try:
        settings = Settings.from_env()
        with AzureSqlConnectionFactory(settings).connect() as connection:
            cursor = connection.cursor()
            report = build_integrity_report(cursor)
            connection.rollback()
    except Exception as exc:
        logging.error("Read-only validation failed: %s", exc)
        return 1
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
