from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any


MIGRATION_006 = Path("sql/006_power_bi_serving_views.sql")
EXPECTED_VIEWS = (
    "vw_product_sku_master",
    "vw_product_listing_current",
    "vw_review_evidence",
    "vw_review_theme_facts",
    "vw_intelligence_signals",
    "vw_intelligence_signal_evidence_facts",
    "vw_competitive_product_pairs",
)

EXPECTED_V1_COUNTS = {
    "product_skus": 203,
    "reviews": 58,
    "theme_assignments": 92,
    "intelligence_signals": 31,
    "signal_evidence_links": 231,
    "competitive_pairs": 6,
}


@dataclass(frozen=True)
class ServingSqlStructuralValidation:
    passed: bool
    issues: tuple[str, ...]
    view_names: tuple[str, ...]


def validate_serving_sql(sql: str) -> ServingSqlStructuralValidation:
    issues: list[str] = []
    if re.search(r"(?im)^\s*GO\s*(?:--.*)?$", sql):
        issues.append("GO separators are incompatible with cursor.execute(sql)")
    for token in (
        "SET XACT_ABORT ON",
        "BEGIN TRANSACTION",
        "COMMIT TRANSACTION",
        "ROLLBACK TRANSACTION",
        "sp_executesql",
    ):
        if token not in sql:
            issues.append(f"missing migration contract token: {token}")

    bodies = _dynamic_sql_bodies(sql)
    names: list[str] = []
    for body in bodies:
        match = re.search(
            r"CREATE\s+OR\s+ALTER\s+VIEW\s+dbo\.(\w+)", body, re.IGNORECASE
        )
        if match:
            names.append(match.group(1).casefold())
    for expected in EXPECTED_VIEWS:
        if names.count(expected.casefold()) != 1:
            issues.append(f"view must be defined exactly once: {expected}")

    required_fragments = (
        "FROM dbo.product_skus AS ps",
        "FROM dbo.product_listings AS pl",
        "ORDER BY po.observed_at DESC, po.price_observation_id DESC",
        "rro.rating_review_observation_id DESC",
        "current_retailer_aggregate_review_count",
        "rating_evidence_type",
        "rsm.mapping_status = 'exact'",
        "STRING_AGG",
        "theme_assignment_count",
        "review_evidence_count",
        "metric_evidence_count",
        "evidence_status",
        "sample_size",
        "COUNT(DISTINCT CASE WHEN brand_name = 'Kidde'",
        "COUNT(DISTINCT CASE WHEN brand_name = 'First Alert'",
        "price_difference_kidde_minus_first_alert",
        "aggregate_rating_difference_kidde_minus_first_alert",
    )
    combined = "\n".join(bodies)
    for fragment in required_fragments:
        if fragment.casefold() not in combined.casefold():
            issues.append(f"missing serving contract fragment: {fragment}")
    if re.search(r"(?i)SELECT\s+(?:TOP\s*\([^)]*\)\s+)?\*", combined):
        issues.append("serving views must not expose SELECT *")
    return ServingSqlStructuralValidation(
        passed=not issues,
        issues=tuple(issues),
        view_names=tuple(names),
    )


def validate_serving_sql_file(path: Path = MIGRATION_006) -> ServingSqlStructuralValidation:
    return validate_serving_sql(path.read_text(encoding="utf-8"))


def validate_live_serving_views(
    cursor: Any, *, expected_counts: dict[str, int] | None = None
) -> dict[str, Any]:
    view_rows = cursor.execute(
        """
        SELECT name
        FROM sys.views
        WHERE schema_id = SCHEMA_ID(N'dbo')
          AND name IN (?, ?, ?, ?, ?, ?, ?)
        ORDER BY name
        """,
        *EXPECTED_VIEWS,
    ).fetchall()
    present = {str(row[0]) for row in view_rows}
    missing = sorted(set(EXPECTED_VIEWS) - present)
    if missing:
        return {
            "validation_passed": False,
            "missing_views": missing,
            "counts": {},
            "violations": [f"missing view: {name}" for name in missing],
            "writes_enabled": False,
        }

    counts = {
        "product_skus": _scalar(cursor, "SELECT COUNT_BIG(*) FROM dbo.vw_product_sku_master"),
        "listings": _scalar(cursor, "SELECT COUNT_BIG(*) FROM dbo.vw_product_listing_current"),
        "reviews": _scalar(cursor, "SELECT COUNT_BIG(*) FROM dbo.vw_review_evidence"),
        "theme_assignments": _scalar(cursor, "SELECT COUNT_BIG(*) FROM dbo.vw_review_theme_facts"),
        "intelligence_signals": _scalar(cursor, "SELECT COUNT_BIG(*) FROM dbo.vw_intelligence_signals"),
        "signal_evidence_links": _scalar(
            cursor, "SELECT COUNT_BIG(*) FROM dbo.vw_intelligence_signal_evidence_facts"
        ),
        "competitive_pairs": _scalar(
            cursor, "SELECT COUNT_BIG(*) FROM dbo.vw_competitive_product_pairs"
        ),
    }
    violations: list[str] = []
    if expected_counts is not None:
        for name, expected in expected_counts.items():
            if counts[name] != expected:
                violations.append(f"{name} count expected {expected}, found {counts[name]}")

    duplicate_queries = {
        "duplicate SKU rows": """
            SELECT COUNT_BIG(*) FROM (
                SELECT product_sku_id FROM dbo.vw_product_sku_master
                GROUP BY product_sku_id HAVING COUNT_BIG(*) > 1
            ) AS duplicate_rows
        """,
        "duplicate listing rows": """
            SELECT COUNT_BIG(*) FROM (
                SELECT listing_id FROM dbo.vw_product_listing_current
                GROUP BY listing_id HAVING COUNT_BIG(*) > 1
            ) AS duplicate_rows
        """,
        "duplicate review rows": """
            SELECT COUNT_BIG(*) FROM (
                SELECT review_id FROM dbo.vw_review_evidence
                GROUP BY review_id HAVING COUNT_BIG(*) > 1
            ) AS duplicate_rows
        """,
        "duplicate signal rows": """
            SELECT COUNT_BIG(*) FROM (
                SELECT intelligence_signal_id FROM dbo.vw_intelligence_signals
                GROUP BY intelligence_signal_id HAVING COUNT_BIG(*) > 1
            ) AS duplicate_rows
        """,
        "duplicate pair rows": """
            SELECT COUNT_BIG(*) FROM (
                SELECT pair_identity FROM dbo.vw_competitive_product_pairs
                GROUP BY pair_identity HAVING COUNT_BIG(*) > 1
            ) AS duplicate_rows
        """,
    }
    for label, query in duplicate_queries.items():
        if _scalar(cursor, query):
            violations.append(label)

    latest_price_violations = _scalar(
        cursor,
        """
        SELECT COUNT_BIG(*)
        FROM dbo.vw_product_listing_current AS current_row
        WHERE current_row.price_observation_id IS NOT NULL
          AND EXISTS (
              SELECT 1 FROM dbo.price_observations AS candidate
              WHERE candidate.listing_id = current_row.listing_id
                AND (candidate.observed_at > current_row.latest_price_observed_at_utc
                     OR (candidate.observed_at = current_row.latest_price_observed_at_utc
                         AND candidate.price_observation_id > current_row.price_observation_id))
          )
        """,
    )
    latest_rating_violations = _scalar(
        cursor,
        """
        SELECT COUNT_BIG(*)
        FROM dbo.vw_product_listing_current AS current_row
        WHERE current_row.rating_review_observation_id IS NOT NULL
          AND EXISTS (
              SELECT 1 FROM dbo.rating_review_observations AS candidate
              WHERE candidate.listing_id = current_row.listing_id
                AND (candidate.observed_at > current_row.latest_rating_review_observed_at_utc
                     OR (candidate.observed_at = current_row.latest_rating_review_observed_at_utc
                         AND candidate.rating_review_observation_id >
                             current_row.rating_review_observation_id))
          )
        """,
    )
    if latest_price_violations:
        violations.append(f"non-latest price selections: {latest_price_violations}")
    if latest_rating_violations:
        violations.append(f"non-latest rating selections: {latest_rating_violations}")

    orphan_queries = {
        "review SKU orphans": """
            SELECT COUNT_BIG(*) FROM dbo.vw_review_evidence AS child
            LEFT JOIN dbo.vw_product_sku_master AS parent
              ON parent.product_sku_id = child.product_sku_id
            WHERE parent.product_sku_id IS NULL
        """,
        "listing SKU orphans": """
            SELECT COUNT_BIG(*) FROM dbo.vw_product_listing_current AS child
            LEFT JOIN dbo.vw_product_sku_master AS parent
              ON parent.product_sku_id = child.product_sku_id
            WHERE child.product_sku_id IS NOT NULL
              AND parent.product_sku_id IS NULL
        """,
        "theme review orphans": """
            SELECT COUNT_BIG(*) FROM dbo.vw_review_theme_facts AS child
            LEFT JOIN dbo.vw_review_evidence AS parent ON parent.review_id = child.review_id
            WHERE parent.review_id IS NULL
        """,
        "signal evidence orphans": """
            SELECT COUNT_BIG(*) FROM dbo.vw_intelligence_signal_evidence_facts AS child
            LEFT JOIN dbo.vw_intelligence_signals AS parent
              ON parent.intelligence_signal_id = child.intelligence_signal_id
            WHERE parent.intelligence_signal_id IS NULL
        """,
        "signal SKU orphans": """
            SELECT COUNT_BIG(*) FROM dbo.vw_intelligence_signals AS child
            LEFT JOIN dbo.vw_product_sku_master AS parent
              ON parent.product_sku_id = child.product_sku_id
            WHERE child.product_sku_id IS NOT NULL
              AND parent.product_sku_id IS NULL
        """,
    }
    for label, query in orphan_queries.items():
        value = _scalar(cursor, query)
        if value:
            violations.append(f"{label}: {value}")

    invalid_pairs = _scalar(
        cursor,
        """
        SELECT COUNT_BIG(*)
        FROM dbo.vw_competitive_product_pairs AS pair
        LEFT JOIN dbo.products AS kp ON kp.product_id = pair.kidde_product_id
        LEFT JOIN dbo.brands AS kb ON kb.brand_id = kp.brand_id
        LEFT JOIN dbo.products AS fp ON fp.product_id = pair.first_alert_product_id
        LEFT JOIN dbo.brands AS fb ON fb.brand_id = fp.brand_id
        WHERE pair.kidde_product_id IS NULL OR pair.kidde_sku_id IS NULL
           OR pair.first_alert_product_id IS NULL OR pair.first_alert_sku_id IS NULL
           OR pair.kidde_product_id = pair.first_alert_product_id
           OR kb.brand_name <> 'Kidde' OR fb.brand_name <> 'First Alert'
        """,
    )
    if invalid_pairs:
        violations.append(f"invalid matched pair rows: {invalid_pairs}")

    incomplete_signals = _scalar(
        cursor,
        """
        SELECT COUNT_BIG(*) FROM dbo.vw_intelligence_signals
        WHERE evidence_status IS NULL OR sample_size IS NULL
        """,
    )
    if incomplete_signals:
        violations.append(f"signals missing evidence status/sample size: {incomplete_signals}")

    required_columns = {
        "vw_product_listing_current": {
            "current_retailer_aggregate_review_count",
            "current_aggregate_rating",
            "aggregate_rating_evidence_type",
            "retailer_review_count_evidence_type",
            "latest_rating_review_observed_at_utc",
        },
        "vw_review_evidence": {
            "captured_review_rating",
            "rating_evidence_type",
            "theme_codes",
            "deterministic_sentiment",
        },
        "vw_intelligence_signals": {
            "evidence_status",
            "sample_size",
            "review_evidence_count",
            "metric_evidence_count",
        },
    }
    for view_name, expected_columns in required_columns.items():
        rows = cursor.execute(
            """
            SELECT c.name
            FROM sys.columns AS c
            WHERE c.object_id = OBJECT_ID(?)
            """,
            f"dbo.{view_name}",
        ).fetchall()
        present_columns = {str(row[0]) for row in rows}
        for column in sorted(expected_columns - present_columns):
            violations.append(f"{view_name} missing stable column {column}")

    return {
        "validation_passed": not violations,
        "missing_views": [],
        "counts": counts,
        "violations": violations,
        "latest_observation_selection": {
            "price_violations": latest_price_violations,
            "rating_violations": latest_rating_violations,
        },
        "writes_enabled": False,
    }


def _dynamic_sql_bodies(sql: str) -> tuple[str, ...]:
    bodies = re.findall(
        r"EXEC\s+sys\.sp_executesql\s+N'((?:''|[^'])*)'\s*;",
        sql,
        flags=re.IGNORECASE | re.DOTALL,
    )
    return tuple(body.replace("''", "'") for body in bodies)


def _scalar(cursor: Any, query: str) -> int:
    row = cursor.execute(query).fetchone()
    return int(row[0]) if row is not None else 0
