from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any, Sequence

import pyodbc

from src.models.evidence import (
    CalculatedMetric,
    CollectionAttempt,
    DeterministicIntelligenceSignal,
    DeterministicReviewAnalysis,
    DeterministicThemeAssignment,
    ReviewRatingEvidence,
    ReviewSkuMapping,
    SignalEvidenceLink,
)
from src.processing.failure_reporting import sanitize_error_message


_METRIC_COLUMNS = (
    "calculated_metric_id",
    "calculation_key",
    "metric_code",
    "metric_name",
    "scope_type",
    "brand_id",
    "category_id",
    "product_id",
    "product_sku_id",
    "listing_id",
    "source_id",
    "taxonomy_term_id",
    "scope_reference",
    "numeric_value",
    "text_value",
    "metric_unit",
    "numerator",
    "denominator",
    "sample_size",
    "calculation_method",
    "calculation_version",
    "measurement_period_start",
    "measurement_period_end",
    "calculated_at",
    "calculation_metadata_json",
    "created_at",
)

_ATTEMPT_COLUMNS = (
    "collection_attempt_id",
    "collection_run_id",
    "source_id",
    "entity_type",
    "entity_reference",
    "request_url",
    "collection_stage",
    "attempt_status",
    "http_status_code",
    "result_classification",
    "error_category",
    "is_retryable",
    "sanitized_error_message",
    "retry_state",
    "retry_count",
    "next_retry_at",
    "attempted_at",
    "completed_at",
    "resolved_at",
    "resolution_notes",
    "created_at",
    "updated_at",
)

_SIGNAL_EVIDENCE_COLUMNS = (
    "intelligence_signal_evidence_id",
    "intelligence_signal_id",
    "evidence_type",
    "review_id",
    "calculated_metric_id",
    "price_observation_id",
    "rating_review_observation_id",
    "product_specification_id",
    "evidence_note",
    "relevance_score",
    "created_at",
)


class EvidencePayloadConflict(RuntimeError):
    pass


@dataclass(frozen=True)
class EvidenceRecordInspection:
    action: str
    record_id: int | None = None
    differing_fields: tuple[str, ...] = ()


def _inspection(
    record_id: int | None,
    stored: dict[str, Any] | None,
    requested: dict[str, Any],
) -> EvidenceRecordInspection:
    if stored is None:
        return EvidenceRecordInspection("create")
    differing = tuple(
        key
        for key in requested
        if _normalize_comparable(stored.get(key))
        != _normalize_comparable(requested.get(key))
    )
    return EvidenceRecordInspection(
        "conflict" if differing else "reuse",
        record_id,
        differing,
    )


class EvidenceRepository:
    """Schema-exact persistence for the additive Backend V1 evidence contract."""

    def update_review_rating_evidence(
        self, cursor: pyodbc.Cursor, evidence: ReviewRatingEvidence
    ) -> None:
        cursor.execute(
            """
            UPDATE dbo.reviews
            SET rating_evidence_type = ?, rating_evidence_notes = ?,
                updated_at = SYSUTCDATETIME()
            WHERE review_id = ?
            """,
            evidence.rating_evidence_type.value,
            evidence.rating_evidence_notes,
            evidence.review_id,
        )
        if getattr(cursor, "rowcount", 1) == 0:
            raise LookupError(f"review {evidence.review_id} was not found")

    def insert_review_sku_mapping(
        self, cursor: pyodbc.Cursor, mapping: ReviewSkuMapping
    ) -> int:
        row = cursor.execute(
            """
            SET NOCOUNT ON;
            INSERT INTO dbo.review_sku_mappings
                (review_id, product_sku_id, mapping_status, confidence_score,
                 mapping_rationale, mapped_by, reviewed_by, reviewed_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?);
            SELECT CAST(SCOPE_IDENTITY() AS BIGINT);
            """,
            mapping.review_id,
            mapping.product_sku_id,
            mapping.mapping_status.value,
            mapping.confidence_score,
            mapping.mapping_rationale,
            mapping.mapped_by,
            mapping.reviewed_by,
            _as_utc_naive(mapping.reviewed_at),
        ).fetchone()
        return _inserted_id(row, "review-to-SKU mapping")

    def get_review_evidence(self, cursor: pyodbc.Cursor, review_id: int) -> dict[str, Any]:
        review = cursor.execute(
            """
            SELECT review_id, source_id, listing_id, star_rating, rating_scale,
                   rating_evidence_type, rating_evidence_notes, review_url, collected_at
            FROM dbo.reviews
            WHERE review_id = ?
            """,
            review_id,
        ).fetchone()
        if review is None:
            raise LookupError(f"review {review_id} was not found")
        mapping_rows = cursor.execute(
            """
            SELECT review_sku_mapping_id, review_id, product_sku_id, mapping_status,
                   confidence_score, mapping_rationale, mapped_by, mapped_at,
                   reviewed_by, reviewed_at
            FROM dbo.review_sku_mappings
            WHERE review_id = ?
            ORDER BY mapped_at, review_sku_mapping_id
            """,
            review_id,
        ).fetchall()
        return {
            **_row_dict(
                review,
                (
                    "review_id",
                    "source_id",
                    "listing_id",
                    "star_rating",
                    "rating_scale",
                    "rating_evidence_type",
                    "rating_evidence_notes",
                    "review_url",
                    "collected_at",
                ),
            ),
            "sku_mappings": [
                _row_dict(
                    row,
                    (
                        "review_sku_mapping_id",
                        "review_id",
                        "product_sku_id",
                        "mapping_status",
                        "confidence_score",
                        "mapping_rationale",
                        "mapped_by",
                        "mapped_at",
                        "reviewed_by",
                        "reviewed_at",
                    ),
                )
                for row in mapping_rows
            ],
        }

    def insert_calculated_metric(
        self, cursor: pyodbc.Cursor, metric: CalculatedMetric
    ) -> int:
        row = cursor.execute(
            """
            SET NOCOUNT ON;
            INSERT INTO dbo.calculated_metrics
                (calculation_key, metric_code, metric_name, scope_type,
                 brand_id, category_id, product_id, product_sku_id, listing_id,
                 source_id, taxonomy_term_id, scope_reference,
                 numeric_value, text_value, metric_unit, numerator, denominator,
                 sample_size, calculation_method, calculation_version,
                 measurement_period_start, measurement_period_end, calculated_at,
                 calculation_metadata_json)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
            SELECT CAST(SCOPE_IDENTITY() AS BIGINT);
            """,
            metric.calculation_key,
            metric.metric_code,
            metric.metric_name,
            metric.scope_type.value,
            metric.brand_id,
            metric.category_id,
            metric.product_id,
            metric.product_sku_id,
            metric.listing_id,
            metric.source_id,
            metric.taxonomy_term_id,
            metric.scope_reference,
            metric.numeric_value,
            metric.text_value,
            metric.metric_unit,
            metric.numerator,
            metric.denominator,
            metric.sample_size,
            metric.calculation_method,
            metric.calculation_version,
            metric.measurement_period_start,
            metric.measurement_period_end,
            _as_utc_naive(metric.calculated_at),
            json.dumps(metric.calculation_metadata, ensure_ascii=False),
        ).fetchone()
        return _inserted_id(row, "calculated metric")

    def insert_or_reuse_calculated_metric(
        self, cursor: pyodbc.Cursor, metric: CalculatedMetric
    ) -> tuple[int, str]:
        inspection = self.inspect_calculated_metric(cursor, metric, lock=True)
        if inspection.action == "reuse":
            return int(inspection.record_id), "reused"
        if inspection.action == "conflict":
            raise EvidencePayloadConflict(
                f"calculated metric key {metric.calculation_key!r} conflicts in fields: "
                + ", ".join(inspection.differing_fields)
            )
        return self.insert_calculated_metric(cursor, metric), "inserted"

    def inspect_calculated_metric(
        self, cursor: pyodbc.Cursor, metric: CalculatedMetric, *, lock: bool = False
    ) -> EvidenceRecordInspection:
        lock_hint = " WITH (UPDLOCK, HOLDLOCK)" if lock else ""
        row = cursor.execute(
            f"""
            SELECT calculated_metric_id, metric_code, metric_name, scope_type,
                   brand_id, category_id, product_id, product_sku_id, listing_id,
                   source_id, taxonomy_term_id, scope_reference, numeric_value,
                   text_value, metric_unit, numerator, denominator, sample_size,
                   calculation_method, calculation_version,
                   measurement_period_start, measurement_period_end,
                   calculation_metadata_json
            FROM dbo.calculated_metrics{lock_hint}
            WHERE calculation_key = ?
            """,
            metric.calculation_key,
        ).fetchone()
        requested = {
            "metric_code": metric.metric_code,
            "metric_name": metric.metric_name,
            "scope_type": metric.scope_type.value,
            "brand_id": metric.brand_id,
            "category_id": metric.category_id,
            "product_id": metric.product_id,
            "product_sku_id": metric.product_sku_id,
            "listing_id": metric.listing_id,
            "source_id": metric.source_id,
            "taxonomy_term_id": metric.taxonomy_term_id,
            "scope_reference": metric.scope_reference,
            "numeric_value": metric.numeric_value,
            "text_value": metric.text_value,
            "metric_unit": metric.metric_unit,
            "numerator": metric.numerator,
            "denominator": metric.denominator,
            "sample_size": metric.sample_size,
            "calculation_method": metric.calculation_method,
            "calculation_version": metric.calculation_version,
            "measurement_period_start": metric.measurement_period_start,
            "measurement_period_end": metric.measurement_period_end,
            "calculation_metadata": metric.calculation_metadata,
        }
        if row is None:
            return _inspection(None, None, requested)
        columns = tuple(key for key in requested if key != "calculation_metadata") + (
            "calculation_metadata_json",
        )
        stored = _row_dict(row[1:], columns)
        stored["calculation_metadata"] = _json_object(
            stored.pop("calculation_metadata_json")
        )
        return _inspection(int(row[0]), stored, requested)

    def insert_or_reuse_review_analysis(
        self, cursor: pyodbc.Cursor, analysis: DeterministicReviewAnalysis
    ) -> tuple[int, str]:
        inspection = self.inspect_review_analysis(cursor, analysis, lock=True)
        if inspection.action == "reuse":
            return int(inspection.record_id), "reused"
        if inspection.action == "conflict":
            raise EvidencePayloadConflict(
                f"review analysis key for review {analysis.review_id} conflicts in fields: "
                + ", ".join(inspection.differing_fields)
            )
        cursor.execute(
            "UPDATE dbo.review_analyses SET is_current = 0 WHERE review_id = ? AND is_current = 1",
            analysis.review_id,
        )
        row = cursor.execute(
            """
            SET NOCOUNT ON;
            INSERT INTO dbo.review_analyses
                (review_id, overall_sentiment, sentiment_score,
                 sentiment_confidence, issue_severity, provider_identifier,
                 model_identifier, analysis_version, analysis_metadata_json,
                 is_current, analyzed_at)
            VALUES (?, ?, NULL, NULL, 'unknown', ?, ?, ?, ?, 1, ?);
            SELECT CAST(SCOPE_IDENTITY() AS BIGINT);
            """,
            analysis.review_id,
            analysis.overall_sentiment,
            analysis.provider_identifier,
            analysis.model_identifier,
            analysis.analysis_version,
            json.dumps(
                {
                    **analysis.analysis_metadata,
                    "rating_used": str(analysis.rating_used) if analysis.rating_used is not None else None,
                    "rating_evidence_type": analysis.rating_evidence_type.value,
                },
                ensure_ascii=False,
            ),
            _as_utc_naive(analysis.analyzed_at),
        ).fetchone()
        return _inserted_id(row, "review analysis"), "inserted"

    def inspect_review_analysis(
        self,
        cursor: pyodbc.Cursor,
        analysis: DeterministicReviewAnalysis,
        *,
        lock: bool = False,
    ) -> EvidenceRecordInspection:
        lock_hint = " WITH (UPDLOCK, HOLDLOCK)" if lock else ""
        row = cursor.execute(
            f"""
            SELECT review_analysis_id, overall_sentiment, sentiment_score,
                   sentiment_confidence, primary_taxonomy_term_id,
                   issue_severity, ai_summary,
                   provider_identifier, model_identifier, analysis_version,
                   analysis_metadata_json
            FROM dbo.review_analyses{lock_hint}
            WHERE review_id = ? AND provider_identifier = ?
              AND model_identifier = ? AND analysis_version = ?
            """,
            analysis.review_id,
            analysis.provider_identifier,
            analysis.model_identifier,
            analysis.analysis_version,
        ).fetchone()
        requested_metadata = {
            **analysis.analysis_metadata,
            "rating_used": str(analysis.rating_used) if analysis.rating_used is not None else None,
            "rating_evidence_type": analysis.rating_evidence_type.value,
        }
        requested = {
            "overall_sentiment": analysis.overall_sentiment,
            "sentiment_score": None,
            "sentiment_confidence": None,
            "primary_taxonomy_term_id": None,
            "issue_severity": "unknown",
            "ai_summary": None,
            "provider_identifier": analysis.provider_identifier,
            "model_identifier": analysis.model_identifier,
            "analysis_version": analysis.analysis_version,
            "analysis_metadata": requested_metadata,
        }
        if row is None:
            return _inspection(None, None, requested)
        stored = _row_dict(
            row[1:],
            (
                "overall_sentiment",
                "sentiment_score",
                "sentiment_confidence",
                "primary_taxonomy_term_id",
                "issue_severity",
                "ai_summary",
                "provider_identifier",
                "model_identifier",
                "analysis_version",
                "analysis_metadata_json",
            ),
        )
        stored["analysis_metadata"] = _json_object(
            stored.pop("analysis_metadata_json")
        )
        return _inspection(int(row[0]), stored, requested)

    def insert_or_reuse_theme_assignment(
        self, cursor: pyodbc.Cursor, assignment: DeterministicThemeAssignment
    ) -> tuple[int, str]:
        inspection = self.inspect_theme_assignment(cursor, assignment, lock=True)
        if inspection.action == "reuse":
            return int(inspection.record_id), "reused"
        if inspection.action == "conflict":
            raise EvidencePayloadConflict(
                f"theme assignment for review {assignment.review_id} and taxonomy term "
                f"{assignment.taxonomy_term_id} conflicts in fields: "
                + ", ".join(inspection.differing_fields)
            )
        cursor.execute(
            """
            UPDATE dbo.review_term_assignments SET is_current = 0
            WHERE review_id = ? AND taxonomy_term_id = ?
              AND assignment_role = 'theme' AND is_current = 1
            """,
            assignment.review_id,
            assignment.taxonomy_term_id,
        )
        row = cursor.execute(
            """
            SET NOCOUNT ON;
            INSERT INTO dbo.review_term_assignments
                (review_id, taxonomy_term_id, review_analysis_id,
                 assignment_role, theme_sentiment, classification_method,
                 classified_by, is_current, classified_at)
            VALUES (?, ?, ?, 'theme', ?, 'rule', ?, 1, ?);
            SELECT CAST(SCOPE_IDENTITY() AS BIGINT);
            """,
            assignment.review_id,
            assignment.taxonomy_term_id,
            assignment.review_analysis_id,
            assignment.theme_sentiment,
            assignment.classified_by,
            _as_utc_naive(assignment.classified_at),
        ).fetchone()
        return _inserted_id(row, "review theme assignment"), "inserted"

    def inspect_theme_assignment(
        self,
        cursor: pyodbc.Cursor,
        assignment: DeterministicThemeAssignment,
        *,
        lock: bool = False,
    ) -> EvidenceRecordInspection:
        lock_hint = " WITH (UPDLOCK, HOLDLOCK)" if lock else ""
        row = cursor.execute(
            f"""
            SELECT review_term_assignment_id, theme_sentiment,
                   sentiment_score, confidence_score, evidence_excerpt,
                   classification_method, classified_by
            FROM dbo.review_term_assignments{lock_hint}
            WHERE review_id = ? AND taxonomy_term_id = ?
              AND assignment_role = 'theme' AND review_analysis_id = ?
            """,
            assignment.review_id,
            assignment.taxonomy_term_id,
            assignment.review_analysis_id,
        ).fetchone()
        requested = {
            "theme_sentiment": assignment.theme_sentiment,
            "sentiment_score": None,
            "confidence_score": None,
            "evidence_excerpt": None,
            "classification_method": "rule",
            "classified_by": assignment.classified_by,
        }
        if row is None:
            return _inspection(None, None, requested)
        stored = _row_dict(
            row[1:],
            (
                "theme_sentiment",
                "sentiment_score",
                "confidence_score",
                "evidence_excerpt",
                "classification_method",
                "classified_by",
            ),
        )
        return _inspection(int(row[0]), stored, requested)

    def insert_or_reuse_intelligence_signal(
        self, cursor: pyodbc.Cursor, signal: DeterministicIntelligenceSignal
    ) -> tuple[int, str]:
        inspection = self.inspect_intelligence_signal(cursor, signal, lock=True)
        if inspection.action == "reuse":
            return int(inspection.record_id), "reused"
        if inspection.action == "conflict":
            raise EvidencePayloadConflict(
                f"intelligence signal key {signal.signal_key!r} conflicts in fields: "
                + ", ".join(inspection.differing_fields)
            )
        row = cursor.execute(
            """
            SET NOCOUNT ON;
            INSERT INTO dbo.intelligence_signals
                (signal_key, signal_type, signal_title, signal_description,
                 severity, priority, brand_id, product_id, listing_id,
                 taxonomy_term_id, signal_status, generator_identifier,
                 generation_version, supporting_metadata_json, generated_at)
            VALUES (?, ?, ?, ?, 'info', 3, ?, ?, ?, ?, 'new', ?, ?, ?, ?);
            SELECT CAST(SCOPE_IDENTITY() AS BIGINT);
            """,
            signal.signal_key,
            signal.signal_type,
            signal.signal_title,
            signal.signal_description,
            signal.brand_id,
            signal.product_id,
            signal.listing_id,
            signal.taxonomy_term_id,
            signal.generator_identifier,
            signal.generation_version,
            json.dumps(signal.supporting_metadata, ensure_ascii=False),
            _as_utc_naive(signal.generated_at),
        ).fetchone()
        return _inserted_id(row, "intelligence signal"), "inserted"

    def inspect_intelligence_signal(
        self,
        cursor: pyodbc.Cursor,
        signal: DeterministicIntelligenceSignal,
        *,
        lock: bool = False,
    ) -> EvidenceRecordInspection:
        lock_hint = " WITH (UPDLOCK, HOLDLOCK)" if lock else ""
        row = cursor.execute(
            f"""
            SELECT intelligence_signal_id, signal_type, signal_title,
                   signal_description, brand_id, product_id,
                   listing_id, taxonomy_term_id, measurement_period_start,
                   measurement_period_end, metric_name, metric_value, metric_unit,
                   generator_identifier, generation_version,
                   supporting_metadata_json
            FROM dbo.intelligence_signals{lock_hint}
            WHERE signal_key = ?
            """,
            signal.signal_key,
        ).fetchone()
        requested = {
            "signal_type": signal.signal_type,
            "signal_title": signal.signal_title,
            "signal_description": signal.signal_description,
            "brand_id": signal.brand_id,
            "product_id": signal.product_id,
            "listing_id": signal.listing_id,
            "taxonomy_term_id": signal.taxonomy_term_id,
            "measurement_period_start": None,
            "measurement_period_end": None,
            "metric_name": None,
            "metric_value": None,
            "metric_unit": None,
            "generator_identifier": signal.generator_identifier,
            "generation_version": signal.generation_version,
            "supporting_metadata": signal.supporting_metadata,
        }
        if row is None:
            return _inspection(None, None, requested)
        stored = _row_dict(
            row[1:],
            tuple(key for key in requested if key != "supporting_metadata")
            + ("supporting_metadata_json",),
        )
        stored["supporting_metadata"] = _json_object(
            stored.pop("supporting_metadata_json")
        )
        return _inspection(int(row[0]), stored, requested)

    def get_calculated_metric(
        self, cursor: pyodbc.Cursor, calculation_key: str
    ) -> dict[str, Any] | None:
        row = cursor.execute(
            f"""
            SELECT {', '.join(_METRIC_COLUMNS)}
            FROM dbo.calculated_metrics
            WHERE calculation_key = ?
            """,
            calculation_key,
        ).fetchone()
        result = _row_dict(row, _METRIC_COLUMNS) if row is not None else None
        if result is not None:
            result["calculation_metadata"] = _json_object(
                result.pop("calculation_metadata_json")
            )
        return result

    def insert_collection_attempt(
        self, cursor: pyodbc.Cursor, attempt: CollectionAttempt
    ) -> int:
        safe_request_url = (
            sanitize_error_message(attempt.request_url, max_length=2048)
            if attempt.request_url
            else None
        )
        safe_message = (
            sanitize_error_message(attempt.sanitized_error_message, max_length=1000)
            if attempt.sanitized_error_message
            else None
        )
        safe_resolution_notes = (
            sanitize_error_message(attempt.resolution_notes, max_length=2000)
            if attempt.resolution_notes
            else None
        )
        row = cursor.execute(
            """
            SET NOCOUNT ON;
            INSERT INTO dbo.collection_attempts
                (collection_run_id, source_id, entity_type, entity_reference,
                 request_url, collection_stage, attempt_status, http_status_code,
                 result_classification, error_category, is_retryable,
                 sanitized_error_message, retry_state, retry_count, next_retry_at,
                 attempted_at, completed_at, resolved_at, resolution_notes)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
            SELECT CAST(SCOPE_IDENTITY() AS BIGINT);
            """,
            attempt.collection_run_id,
            attempt.source_id,
            attempt.entity_type,
            attempt.entity_reference,
            safe_request_url,
            attempt.collection_stage,
            attempt.attempt_status.value,
            attempt.http_status_code,
            attempt.result_classification,
            attempt.error_category,
            attempt.is_retryable,
            safe_message,
            attempt.retry_state.value,
            attempt.retry_count,
            _as_utc_naive(attempt.next_retry_at),
            _as_utc_naive(attempt.attempted_at),
            _as_utc_naive(attempt.completed_at),
            _as_utc_naive(attempt.resolved_at),
            safe_resolution_notes,
        ).fetchone()
        return _inserted_id(row, "collection attempt")

    def get_collection_attempt(
        self, cursor: pyodbc.Cursor, collection_attempt_id: int
    ) -> dict[str, Any] | None:
        row = cursor.execute(
            f"""
            SELECT {', '.join(_ATTEMPT_COLUMNS)}
            FROM dbo.collection_attempts
            WHERE collection_attempt_id = ?
            """,
            collection_attempt_id,
        ).fetchone()
        return _row_dict(row, _ATTEMPT_COLUMNS) if row is not None else None

    def insert_signal_evidence(
        self, cursor: pyodbc.Cursor, link: SignalEvidenceLink
    ) -> int:
        row = cursor.execute(
            """
            SET NOCOUNT ON;
            INSERT INTO dbo.intelligence_signal_evidence
                (intelligence_signal_id, evidence_type, review_id,
                 calculated_metric_id, price_observation_id,
                 rating_review_observation_id, product_specification_id,
                 evidence_note, relevance_score)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?);
            SELECT CAST(SCOPE_IDENTITY() AS BIGINT);
            """,
            link.intelligence_signal_id,
            link.evidence_type.value,
            link.review_id,
            link.calculated_metric_id,
            link.price_observation_id,
            link.rating_review_observation_id,
            link.product_specification_id,
            link.evidence_note,
            link.relevance_score,
        ).fetchone()
        return _inserted_id(row, "signal evidence link")

    def insert_or_reuse_signal_evidence(
        self, cursor: pyodbc.Cursor, link: SignalEvidenceLink
    ) -> tuple[int, str]:
        inspection = self.inspect_signal_evidence(cursor, link, lock=True)
        if inspection.action == "reuse":
            return int(inspection.record_id), "reused"
        if inspection.action == "conflict":
            raise EvidencePayloadConflict(
                f"signal evidence for signal {link.intelligence_signal_id} conflicts in fields: "
                + ", ".join(inspection.differing_fields)
            )
        return self.insert_signal_evidence(cursor, link), "inserted"

    def inspect_signal_evidence(
        self, cursor: pyodbc.Cursor, link: SignalEvidenceLink, *, lock: bool = False
    ) -> EvidenceRecordInspection:
        target_column, target_id = {
            "review": ("review_id", link.review_id),
            "calculated_metric": ("calculated_metric_id", link.calculated_metric_id),
            "price_observation": ("price_observation_id", link.price_observation_id),
            "rating_review_observation": (
                "rating_review_observation_id",
                link.rating_review_observation_id,
            ),
            "product_specification": (
                "product_specification_id",
                link.product_specification_id,
            ),
        }[link.evidence_type.value]
        lock_hint = " WITH (UPDLOCK, HOLDLOCK)" if lock else ""
        row = cursor.execute(
            f"""
            SELECT intelligence_signal_evidence_id, evidence_type,
                   evidence_note, relevance_score
            FROM dbo.intelligence_signal_evidence{lock_hint}
            WHERE intelligence_signal_id = ? AND {target_column} = ?
            """,
            link.intelligence_signal_id,
            target_id,
        ).fetchone()
        requested = {
            "evidence_type": link.evidence_type.value,
            "evidence_note": link.evidence_note,
            "relevance_score": link.relevance_score,
        }
        if row is None:
            return _inspection(None, None, requested)
        stored = _row_dict(
            row[1:], ("evidence_type", "evidence_note", "relevance_score")
        )
        return _inspection(int(row[0]), stored, requested)

    def list_signal_evidence(
        self, cursor: pyodbc.Cursor, intelligence_signal_id: int
    ) -> list[dict[str, Any]]:
        rows = cursor.execute(
            f"""
            SELECT {', '.join(_SIGNAL_EVIDENCE_COLUMNS)}
            FROM dbo.intelligence_signal_evidence
            WHERE intelligence_signal_id = ?
            ORDER BY intelligence_signal_evidence_id
            """,
            intelligence_signal_id,
        ).fetchall()
        return [_row_dict(row, _SIGNAL_EVIDENCE_COLUMNS) for row in rows]


def _inserted_id(row: Sequence[Any] | None, entity: str) -> int:
    if row is None:
        raise RuntimeError(f"{entity} insert did not return an ID")
    return int(row[0])


def _row_dict(row: Sequence[Any], columns: Sequence[str]) -> dict[str, Any]:
    return {column: row[index] for index, column in enumerate(columns)}


def _json_object(value: Any) -> dict[str, Any]:
    if value is None or value == "":
        return {}
    if isinstance(value, dict):
        return value
    parsed = json.loads(str(value))
    return parsed if isinstance(parsed, dict) else {}


def _normalize_comparable(value: Any) -> Any:
    if isinstance(value, Decimal):
        return value.normalize()
    if isinstance(value, dict):
        return {
            str(key): _normalize_comparable(item)
            for key, item in sorted(value.items(), key=lambda pair: str(pair[0]))
        }
    if isinstance(value, (list, tuple)):
        return tuple(_normalize_comparable(item) for item in value)
    return value


def _as_utc_naive(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value
    return value.astimezone(timezone.utc).replace(tzinfo=None)
