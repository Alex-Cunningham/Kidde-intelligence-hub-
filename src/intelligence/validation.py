from __future__ import annotations

from typing import Any


DATASET_ORIGIN = "preliminary_findings_2026-08-22"
EXPECTED_BACKEND_V1_COUNTS = {
    "reviews": 58,
    "exact_review_sku_mappings": 58,
    "review_analyses": 58,
    "theme_assignments": 92,
    "calculated_metrics": 492,
    "intelligence_signals": 31,
    "signal_review_links": 167,
    "signal_metric_links": 64,
    "total_evidence_links": 231,
}


def validate_dataset_scope(
    cursor: Any,
    output: dict[str, Any],
    *,
    dataset_origin: str = DATASET_ORIGIN,
) -> dict[str, Any]:
    expected_review_ids = {row["review_id"] for row in output["sentiment_results"]}
    expected_metric_keys = {
        row["calculation_key"] for row in output["calculated_metrics"]
    }
    expected_signal_keys = {row["signal_key"] for row in output["intelligence_signals"]}
    analysis_version = output["analysis_metadata"]["analysis_version"]
    metric_prefix = _key_prefix(expected_metric_keys)
    signal_prefix = _key_prefix(expected_signal_keys)

    actual_review_id_rows = [
        str(row[0])
        for row in cursor.execute(
            """
            SELECT JSON_VALUE(raw_metadata_json, '$.dataset_review_id')
            FROM dbo.reviews
            WHERE JSON_VALUE(raw_metadata_json, '$.evidence_origin') = ?
            """,
            dataset_origin,
        ).fetchall()
        if row[0] is not None
    ]
    actual_review_ids = set(actual_review_id_rows)
    exact_mappings = _scalar(
        cursor,
        """
        SELECT COUNT_BIG(*)
        FROM dbo.review_sku_mappings AS rsm
        INNER JOIN dbo.reviews AS r ON r.review_id = rsm.review_id
        WHERE JSON_VALUE(r.raw_metadata_json, '$.evidence_origin') = ?
          AND rsm.mapping_status = 'exact'
        """,
        dataset_origin,
    )
    review_analyses = _scalar(
        cursor,
        """
        SELECT COUNT_BIG(*)
        FROM dbo.review_analyses AS ra
        INNER JOIN dbo.reviews AS r ON r.review_id = ra.review_id
        WHERE JSON_VALUE(r.raw_metadata_json, '$.evidence_origin') = ?
          AND ra.provider_identifier = 'deterministic-rule-engine'
          AND ra.model_identifier = 'rating-threshold-v1'
          AND ra.analysis_version = ?
        """,
        dataset_origin,
        analysis_version,
    )
    theme_assignments = _scalar(
        cursor,
        """
        SELECT COUNT_BIG(*)
        FROM dbo.review_term_assignments AS rta
        INNER JOIN dbo.review_analyses AS ra
            ON ra.review_analysis_id = rta.review_analysis_id
           AND ra.review_id = rta.review_id
        INNER JOIN dbo.reviews AS r ON r.review_id = ra.review_id
        WHERE JSON_VALUE(r.raw_metadata_json, '$.evidence_origin') = ?
          AND ra.provider_identifier = 'deterministic-rule-engine'
          AND ra.model_identifier = 'rating-threshold-v1'
          AND ra.analysis_version = ?
          AND rta.assignment_role = 'theme'
        """,
        dataset_origin,
        analysis_version,
    )
    actual_metric_keys = {
        str(row[0])
        for row in cursor.execute(
            "SELECT calculation_key FROM dbo.calculated_metrics WHERE calculation_key LIKE ?",
            f"{metric_prefix}%",
        ).fetchall()
    }
    actual_signal_keys = {
        str(row[0])
        for row in cursor.execute(
            "SELECT signal_key FROM dbo.intelligence_signals WHERE signal_key LIKE ?",
            f"{signal_prefix}%",
        ).fetchall()
    }
    link_rows = cursor.execute(
        """
        SELECT ise.evidence_type, COUNT_BIG(*)
        FROM dbo.intelligence_signal_evidence AS ise
        INNER JOIN dbo.intelligence_signals AS s
            ON s.intelligence_signal_id = ise.intelligence_signal_id
        WHERE s.signal_key LIKE ?
        GROUP BY ise.evidence_type
        """,
        f"{signal_prefix}%",
    ).fetchall()
    links = {str(row[0]): int(row[1]) for row in link_rows}
    counts = {
        "reviews": len(actual_review_id_rows),
        "exact_review_sku_mappings": exact_mappings,
        "review_analyses": review_analyses,
        "theme_assignments": theme_assignments,
        "calculated_metrics": len(actual_metric_keys),
        "intelligence_signals": len(actual_signal_keys),
        "signal_review_links": links.get("review", 0),
        "signal_metric_links": links.get("calculated_metric", 0),
        "total_evidence_links": sum(links.values()),
    }
    expected_counts = {
        "reviews": len(expected_review_ids),
        "exact_review_sku_mappings": len(expected_review_ids),
        "review_analyses": len(expected_review_ids),
        "theme_assignments": sum(
            len(row["theme_codes"]) for row in output["sentiment_results"]
        ),
        "calculated_metrics": len(expected_metric_keys),
        "intelligence_signals": len(expected_signal_keys),
        "signal_review_links": sum(
            len(row["supporting_review_ids"])
            for row in output["intelligence_signals"]
        ),
        "signal_metric_links": sum(
            len(row["supporting_calculated_metric_keys"])
            for row in output["intelligence_signals"]
        ),
        "total_evidence_links": sum(
            len(row["supporting_review_ids"])
            + len(row["supporting_calculated_metric_keys"])
            for row in output["intelligence_signals"]
        ),
    }
    canonical_export = expected_counts == EXPECTED_BACKEND_V1_COUNTS
    count_checks = {
        key: counts[key] == expected_counts[key] for key in expected_counts
    }
    key_checks = {
        "review_ids": actual_review_ids == expected_review_ids,
        "metric_keys": actual_metric_keys == expected_metric_keys,
        "signal_keys": actual_signal_keys == expected_signal_keys,
    }
    return {
        "dataset_origin": dataset_origin,
        "analysis_version": analysis_version,
        "counts": counts,
        "expected_counts": expected_counts,
        "canonical_export_counts_valid": canonical_export,
        "count_checks": count_checks,
        "key_checks": key_checks,
        "missing_review_ids": sorted(expected_review_ids - actual_review_ids),
        "unexpected_review_ids": sorted(actual_review_ids - expected_review_ids),
        "duplicate_review_ids": sorted(
            review_id
            for review_id in actual_review_ids
            if actual_review_id_rows.count(review_id) > 1
        ),
        "missing_metric_keys": sorted(expected_metric_keys - actual_metric_keys),
        "unexpected_metric_keys": sorted(actual_metric_keys - expected_metric_keys),
        "missing_signal_keys": sorted(expected_signal_keys - actual_signal_keys),
        "unexpected_signal_keys": sorted(actual_signal_keys - expected_signal_keys),
        "validation_passed": canonical_export
        and all(count_checks.values())
        and all(key_checks.values()),
    }


def _key_prefix(keys: set[str]) -> str:
    if not keys:
        raise ValueError("expected natural-key population cannot be empty")
    prefixes = {":".join(key.split(":")[:2]) + ":" for key in keys}
    if len(prefixes) != 1:
        raise ValueError(f"expected keys do not share one analysis/population prefix: {prefixes}")
    return next(iter(prefixes))


def _scalar(cursor: Any, query: str, *params: Any) -> int:
    row = cursor.execute(query, *params).fetchone()
    if row is None:
        raise RuntimeError("validation query returned no scalar row")
    return int(row[0])
