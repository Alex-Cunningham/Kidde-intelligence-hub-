from __future__ import annotations

from collections import defaultdict
from typing import Any

from src.processing.normalization import normalize_identifier


REQUIRED_001_004_OBJECTS = (
    "brands",
    "product_categories",
    "products",
    "data_sources",
    "collection_runs",
    "product_listings",
    "price_observations",
    "rating_review_observations",
    "product_specifications",
    "reviews",
    "review_taxonomy_terms",
    "review_analyses",
    "review_term_assignments",
    "intelligence_signals",
    "product_skus",
    "product_listing_skus",
)

MIGRATION_005_TABLE_COLUMNS = {
    "review_sku_mappings": {
        "review_sku_mapping_id",
        "review_id",
        "product_sku_id",
        "mapping_status",
    },
    "calculated_metrics": {
        "calculated_metric_id",
        "calculation_key",
        "metric_code",
        "scope_type",
        "numeric_value",
        "text_value",
        "calculation_version",
    },
    "collection_attempts": {
        "collection_attempt_id",
        "source_id",
        "entity_type",
        "attempt_status",
        "retry_state",
    },
    "intelligence_signal_evidence": {
        "intelligence_signal_evidence_id",
        "intelligence_signal_id",
        "evidence_type",
        "review_id",
        "calculated_metric_id",
    },
}

SOURCE_EXPECTATIONS = {
    "eBay US": ("retailer", "https://www.ebay.com"),
    "eBay Canada": ("retailer", "https://www.ebay.ca"),
    "Walmart Business": ("retailer", "https://business.walmart.com"),
}

MIGRATION_005_COLUMN_DEFINITIONS = {
    ("reviews", "rating_evidence_type"): ("varchar", 30, False),
    ("reviews", "rating_evidence_notes"): ("nvarchar", 1000, True),
    ("intelligence_signals", "signal_key"): ("nvarchar", 500, True),
    ("calculated_metrics", "calculation_key"): ("nvarchar", 500, False),
    ("review_sku_mappings", "mapping_status"): ("varchar", 40, False),
    ("intelligence_signal_evidence", "evidence_type"): ("varchar", 40, False),
}


def build_live_schema_preflight(cursor: Any, output: dict[str, Any]) -> dict[str, Any]:
    table_rows = cursor.execute(
        """
        SELECT t.name, c.name, TYPE_NAME(c.user_type_id), c.max_length, c.is_nullable
        FROM sys.tables AS t
        LEFT JOIN sys.columns AS c ON c.object_id = t.object_id
        WHERE SCHEMA_NAME(t.schema_id) = 'dbo'
        ORDER BY t.name, c.column_id
        """
    ).fetchall()
    columns: dict[str, set[str]] = defaultdict(set)
    definitions: dict[tuple[str, str], tuple[str, int, bool]] = {}
    for row in table_rows:
        columns[str(row[0])].add(str(row[1]))
        definitions[(str(row[0]), str(row[1]))] = (
            str(row[2]),
            int(row[3]),
            bool(row[4]),
        )
    missing_001_004 = [name for name in REQUIRED_001_004_OBJECTS if name not in columns]
    conflicts: list[str] = []
    component_presence: dict[str, bool] = {}
    for table, required_columns in MIGRATION_005_TABLE_COLUMNS.items():
        component_presence[f"table:{table}"] = table in columns
        if table in columns:
            missing_columns = sorted(required_columns - columns[table])
            if missing_columns:
                conflicts.append(
                    f"dbo.{table} exists but is missing columns {missing_columns}"
                )
    for table, column in (
        ("reviews", "rating_evidence_type"),
        ("reviews", "rating_evidence_notes"),
        ("intelligence_signals", "signal_key"),
    ):
        component_presence[f"column:{table}.{column}"] = column in columns.get(table, set())
    for key, expected in MIGRATION_005_COLUMN_DEFINITIONS.items():
        if key not in definitions:
            continue
        actual_type, actual_bytes, actual_nullable = definitions[key]
        expected_type, expected_chars, expected_nullable = expected
        expected_bytes = expected_chars * 2 if expected_type == "nvarchar" else expected_chars
        if (
            actual_type.casefold() != expected_type
            or actual_bytes != expected_bytes
            or actual_nullable != expected_nullable
        ):
            conflicts.append(
                f"dbo.{key[0]}.{key[1]} definition conflict: expected "
                f"{expected_type}({expected_chars}) nullable={expected_nullable}, found "
                f"{actual_type} bytes={actual_bytes} nullable={actual_nullable}"
            )

    present_count = sum(component_presence.values())
    migration_state = (
        "absent"
        if present_count == 0
        else "complete"
        if present_count == len(component_presence)
        else "partial"
    )
    source_rows = cursor.execute(
        """
        SELECT source_name, source_type, base_url, is_approved, is_active
        FROM dbo.data_sources
        WHERE source_name IN ('eBay US', 'eBay Canada', 'Walmart Business')
        ORDER BY source_name
        """
    ).fetchall() if "data_sources" in columns else []
    source_state = {
        str(row[0]): {
            "source_type": str(row[1]),
            "base_url": str(row[2]) if row[2] is not None else None,
            "is_approved": bool(row[3]),
            "is_active": bool(row[4]),
        }
        for row in source_rows
    }
    for name, (source_type, base_url) in SOURCE_EXPECTATIONS.items():
        state = source_state.get(name)
        if state is None:
            continue
        if (
            state["source_type"] != source_type
            or state["base_url"] != base_url
            or not state["is_approved"]
            or not state["is_active"]
        ):
            conflicts.append(f"governed source {name!r} conflicts with migration 005")

    sku_resolution = _reviewed_sku_state(cursor, output) if not missing_001_004 else {}
    conflicts.extend(sku_resolution.get("conflicts", []))
    metric_keys = {row["calculation_key"] for row in output["calculated_metrics"]}
    signal_keys = {row["signal_key"] for row in output["intelligence_signals"]}
    existing_metric_keys = _existing_keys(
        cursor, "dbo.calculated_metrics", "calculation_key", metric_keys
    ) if "calculated_metrics" in columns else []
    existing_signal_keys = _existing_keys(
        cursor, "dbo.intelligence_signals", "signal_key", signal_keys
    ) if "signal_key" in columns.get("intelligence_signals", set()) else []
    natural_key_duplicates = _natural_key_duplicate_counts(cursor, columns)
    if any(natural_key_duplicates.values()):
        conflicts.append(f"natural-key duplicates exist: {natural_key_duplicates}")
    return {
        "required_001_004_objects": len(REQUIRED_001_004_OBJECTS),
        "missing_001_004_objects": missing_001_004,
        "migration_005_state": migration_state,
        "migration_005_components": component_presence,
        "governed_source_state": source_state,
        "reviewed_sku_state": sku_resolution,
        "existing_metric_keys": sorted(existing_metric_keys),
        "existing_signal_keys": sorted(existing_signal_keys),
        "natural_key_duplicate_counts": natural_key_duplicates,
        "conflicts": sorted(set(conflicts)),
        "preflight_passed": not missing_001_004 and not conflicts,
        "select_only": True,
    }


def _reviewed_sku_state(cursor: Any, output: dict[str, Any]) -> dict[str, Any]:
    expected = {
        (row["brand"], row["model_sku"])
        for row in output["sentiment_results"]
    }
    brands = {brand for brand, _ in expected}
    placeholders = ", ".join("?" for _ in brands)
    rows = cursor.execute(
        f"""
        SELECT b.brand_name, ps.product_sku_id, ps.model_number,
               ps.manufacturer_sku, ps.gtin, ps.internal_sku
        FROM dbo.product_skus AS ps
        INNER JOIN dbo.products AS p ON p.product_id = ps.product_id
        INNER JOIN dbo.brands AS b ON b.brand_id = p.brand_id
        WHERE b.brand_name IN ({placeholders}) AND ps.is_active_record = 1
        """,
        *sorted(brands),
    ).fetchall()
    candidates: dict[str, list[int]] = {}
    conflicts: list[str] = []
    missing: list[str] = []
    for brand, model_sku in sorted(expected):
        requested = {
            token
            for token in (
                normalize_identifier(value) for value in model_sku.split("/")
            )
            if token
        }
        ids = {
            int(row[1])
            for row in rows
            if row[0] == brand
            and requested.intersection(
                {
                    token
                    for token in (
                        normalize_identifier(value) for value in row[2:6]
                    )
                    if token
                }
            )
        }
        key = f"{brand}|{model_sku}"
        candidates[key] = sorted(ids)
        if not ids:
            missing.append(key)
        elif len(ids) > 1:
            conflicts.append(f"reviewed SKU {key!r} resolves to {sorted(ids)}")
    return {
        "candidate_product_sku_ids": candidates,
        "resolved": sum(len(ids) == 1 for ids in candidates.values()),
        "missing": missing,
        "conflicts": conflicts,
    }


def _existing_keys(
    cursor: Any, table: str, column: str, keys: set[str]
) -> list[str]:
    if not keys:
        return []
    placeholders = ", ".join("?" for _ in keys)
    return [
        str(row[0])
        for row in cursor.execute(
            f"SELECT {column} FROM {table} WHERE {column} IN ({placeholders})",
            *sorted(keys),
        ).fetchall()
    ]


def _natural_key_duplicate_counts(
    cursor: Any, columns: dict[str, set[str]]
) -> dict[str, int]:
    checks = {
        "dataset_review_id": (
            "reviews",
            "raw_metadata_json",
            """
            SELECT COUNT_BIG(*) FROM
            (
                SELECT JSON_VALUE(raw_metadata_json, '$.dataset_review_id') AS key_value
                FROM dbo.reviews
                WHERE JSON_VALUE(raw_metadata_json, '$.dataset_review_id') IS NOT NULL
                GROUP BY JSON_VALUE(raw_metadata_json, '$.dataset_review_id')
                HAVING COUNT_BIG(*) > 1
            ) AS duplicates
            """,
        ),
        "calculation_key": (
            "calculated_metrics",
            "calculation_key",
            "SELECT COUNT_BIG(*) FROM (SELECT calculation_key FROM dbo.calculated_metrics GROUP BY calculation_key HAVING COUNT_BIG(*) > 1) AS duplicates",
        ),
        "signal_key": (
            "intelligence_signals",
            "signal_key",
            "SELECT COUNT_BIG(*) FROM (SELECT signal_key FROM dbo.intelligence_signals WHERE signal_key IS NOT NULL GROUP BY signal_key HAVING COUNT_BIG(*) > 1) AS duplicates",
        ),
        "review_analysis_key": (
            "review_analyses",
            "analysis_version",
            "SELECT COUNT_BIG(*) FROM (SELECT review_id, provider_identifier, model_identifier, analysis_version FROM dbo.review_analyses GROUP BY review_id, provider_identifier, model_identifier, analysis_version HAVING COUNT_BIG(*) > 1) AS duplicates",
        ),
    }
    result: dict[str, int] = {}
    for name, (table, required_column, query) in checks.items():
        if table not in columns or required_column not in columns[table]:
            result[name] = 0
            continue
        row = cursor.execute(query).fetchone()
        result[name] = int(row[0]) if row is not None else 0
    return result
