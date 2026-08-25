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


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Validate governed review evidence using SELECT-only Azure queries"
    )
    parser.add_argument("--expected-reviews", type=int)
    parser.add_argument("--expected-exact-mappings", type=int)
    return parser.parse_args(argv)


def build_review_evidence_report(cursor) -> dict[str, object]:
    return {
        "reviews": _scalar(cursor, "SELECT COUNT_BIG(*) FROM dbo.reviews"),
        "ratings_by_evidence_type": _rows(
            cursor,
            """
            SELECT rating_evidence_type, COUNT_BIG(*)
            FROM dbo.reviews
            GROUP BY rating_evidence_type
            ORDER BY rating_evidence_type
            """,
            "rating_evidence_type",
            "reviews",
        ),
        "reviews_by_source": _rows(
            cursor,
            """
            SELECT ds.source_name, COUNT_BIG(*)
            FROM dbo.reviews AS r
            INNER JOIN dbo.data_sources AS ds ON ds.source_id = r.source_id
            GROUP BY ds.source_name
            ORDER BY ds.source_name
            """,
            "source",
            "reviews",
        ),
        "mappings_by_status": _rows(
            cursor,
            """
            SELECT mapping_status, COUNT_BIG(*)
            FROM dbo.review_sku_mappings
            GROUP BY mapping_status
            ORDER BY mapping_status
            """,
            "mapping_status",
            "mappings",
        ),
        "integrity": {
            "reviews_without_mapping": _scalar(
                cursor,
                """
                SELECT COUNT_BIG(*)
                FROM dbo.reviews AS r
                WHERE NOT EXISTS
                (
                    SELECT 1 FROM dbo.review_sku_mappings AS rsm
                    WHERE rsm.review_id = r.review_id
                )
                """,
            ),
            "orphaned_mappings": _scalar(
                cursor,
                """
                SELECT COUNT_BIG(*)
                FROM dbo.review_sku_mappings AS rsm
                LEFT JOIN dbo.reviews AS r ON r.review_id = rsm.review_id
                LEFT JOIN dbo.product_skus AS ps ON ps.product_sku_id = rsm.product_sku_id
                WHERE r.review_id IS NULL
                   OR (rsm.product_sku_id IS NOT NULL AND ps.product_sku_id IS NULL)
                """,
            ),
            "exact_listing_product_sku_mismatches": _scalar(
                cursor,
                """
                SELECT COUNT_BIG(*)
                FROM dbo.review_sku_mappings AS rsm
                INNER JOIN dbo.reviews AS r ON r.review_id = rsm.review_id
                INNER JOIN dbo.product_skus AS ps ON ps.product_sku_id = rsm.product_sku_id
                INNER JOIN dbo.product_listings AS pl ON pl.listing_id = r.listing_id
                WHERE rsm.mapping_status = 'exact'
                  AND pl.product_id <> ps.product_id
                """,
            ),
            "invalid_rating_evidence": _scalar(
                cursor,
                """
                SELECT COUNT_BIG(*)
                FROM dbo.reviews
                WHERE (rating_evidence_type = 'missing' AND star_rating IS NOT NULL)
                   OR (rating_evidence_type IN ('source_observed', 'calculated')
                       AND star_rating IS NULL)
                """,
            ),
        },
    }


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    try:
        with AzureSqlConnectionFactory(Settings.from_env()).connect() as connection:
            cursor = connection.cursor()
            report = build_review_evidence_report(cursor)
            connection.rollback()
    except Exception as exc:
        logging.error("Read-only review validation failed: %s", exc)
        return 1
    checks = {
        "expected_reviews": (
            args.expected_reviews is None or report["reviews"] == args.expected_reviews
        ),
        "expected_exact_mappings": (
            args.expected_exact_mappings is None
            or _status_count(report["mappings_by_status"], "exact")
            == args.expected_exact_mappings
        ),
        "integrity": all(value == 0 for value in report["integrity"].values()),
    }
    output = {**report, "checks": checks, "validation_passed": all(checks.values())}
    print(json.dumps(output, indent=2))
    return 0 if output["validation_passed"] else 2


def _scalar(cursor, query: str) -> int:
    return int(cursor.execute(query).fetchone()[0])


def _rows(
    cursor, query: str, key_name: str, value_name: str
) -> list[dict[str, object]]:
    return [
        {key_name: str(row[0]), value_name: int(row[1])}
        for row in cursor.execute(query).fetchall()
    ]


def _status_count(rows: object, status: str) -> int:
    if not isinstance(rows, list):
        return 0
    return sum(
        int(row.get("mappings", 0))
        for row in rows
        if isinstance(row, dict) and row.get("mapping_status") == status
    )


if __name__ == "__main__":
    raise SystemExit(main())
