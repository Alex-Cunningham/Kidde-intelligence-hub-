from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from src.database.evidence_repository import EvidenceRepository
from src.models.evidence import (
    CalculatedMetric,
    DeterministicIntelligenceSignal,
    DeterministicReviewAnalysis,
    DeterministicThemeAssignment,
    MetricScopeType,
    RatingEvidenceType,
    SignalEvidenceLink,
    SignalEvidenceType,
)


# V1 classifications use the closest already-governed 004 taxonomy term. The
# exact V1 theme code remains in review-analysis metadata and calculated metrics.
THEME_TO_GOVERNED_TERM = {
    "installation_setup": "installation_setup",
    "ten_year_battery_convenience": "long_battery_life",
    "replacement_end_of_life": "battery_life",
    "value_price": "value_price",
    "placement_compact_design": "product_design",
    "safety_peace_of_mind": "peace_of_mind",
    "early_failure_short_life": "premature_failure",
    "nuisance_random_alarms": "false_nuisance_alarm",
    "display_status_confusion": "troubleshooting_information_gap",
    "connector_adapter_compatibility": "installation_setup",
}


@dataclass(frozen=True)
class AnalysisIdentityMap:
    """Database identities resolved only during a future approved write."""

    review_ids: dict[str, int]
    brand_ids: dict[str, int] = field(default_factory=dict)
    category_ids: dict[str, int] = field(default_factory=dict)
    product_sku_ids: dict[str, int] = field(default_factory=dict)
    taxonomy_term_ids: dict[str, int] = field(default_factory=dict)


@dataclass(frozen=True)
class PersistenceSummary:
    review_analyses_inserted: int = 0
    review_analyses_reused: int = 0
    theme_assignments_inserted: int = 0
    theme_assignments_reused: int = 0
    metrics_inserted: int = 0
    metrics_reused: int = 0
    signals_inserted: int = 0
    signals_reused: int = 0
    evidence_links_inserted: int = 0
    evidence_links_reused: int = 0


@dataclass(frozen=True)
class PersistencePlan:
    expected: PersistenceSummary
    conflicts: tuple[str, ...] = ()

    @property
    def valid(self) -> bool:
        return not self.conflicts

    def summary(self) -> dict[str, Any]:
        return {
            "expected_creates": {
                key.removesuffix("_inserted"): value
                for key, value in self.expected.__dict__.items()
                if key.endswith("_inserted")
            },
            "expected_reuses": {
                key.removesuffix("_reused"): value
                for key, value in self.expected.__dict__.items()
                if key.endswith("_reused")
            },
            "conflicts": list(self.conflicts),
            "persistence_plan_valid": self.valid,
        }


def validate_persistence_manifest(output: dict[str, Any]) -> dict[str, int | bool]:
    """Validate natural keys and lineage without constructing a DB connection."""
    sentiments = output["sentiment_results"]
    metrics = output["calculated_metrics"]
    signals = output["intelligence_signals"]
    review_ids = {row["review_id"] for row in sentiments}
    metric_keys = {row["calculation_key"] for row in metrics}
    signal_keys = {row["signal_key"] for row in signals}
    if len(review_ids) != len(sentiments):
        raise ValueError("duplicate review analysis natural key")
    if len(metric_keys) != len(metrics):
        raise ValueError("duplicate calculated metric natural key")
    if len(signal_keys) != len(signals):
        raise ValueError("duplicate intelligence signal natural key")
    for signal in signals:
        if not set(signal["supporting_review_ids"]).issubset(review_ids):
            raise ValueError(f"signal {signal['signal_key']} references an unknown review")
        if not set(signal["supporting_calculated_metric_keys"]).issubset(metric_keys):
            raise ValueError(f"signal {signal['signal_key']} references an unknown metric")
    return {
        "valid": True,
        "review_analysis_count": len(sentiments),
        "theme_assignment_count": sum(len(row["theme_codes"]) for row in sentiments),
        "calculated_metric_count": len(metrics),
        "intelligence_signal_count": len(signals),
    }


class BackendV1AnalysisPersistenceService:
    """Cursor-scoped idempotent writer; it never opens an Azure connection."""

    def __init__(self, repository: EvidenceRepository | None = None) -> None:
        self.repository = repository or EvidenceRepository()

    def persist(
        self,
        cursor: Any,
        output: dict[str, Any],
        identities: AnalysisIdentityMap,
        *,
        expected_plan: PersistencePlan | None = None,
    ) -> PersistenceSummary:
        validate_persistence_manifest(output)
        counts: dict[str, int] = defaultdict_int()
        analysis_ids: dict[str, int] = {}
        for row in output["sentiment_results"]:
            review_db_id = _required(identities.review_ids, row["review_id"], "review")
            record = _review_analysis(row, review_db_id, output)
            analysis_id, action = self.repository.insert_or_reuse_review_analysis(cursor, record)
            counts[f"review_analyses_{action}"] += 1
            analysis_ids[row["review_id"]] = analysis_id
            for theme_code in row["theme_codes"]:
                term_code = THEME_TO_GOVERNED_TERM[theme_code]
                taxonomy_id = _required(identities.taxonomy_term_ids, term_code, "taxonomy term")
                assignment = _theme_assignment(
                    row, review_db_id, analysis_id, taxonomy_id, output
                )
                _, assignment_action = self.repository.insert_or_reuse_theme_assignment(cursor, assignment)
                counts[f"theme_assignments_{assignment_action}"] += 1

        metric_ids: dict[str, int] = {}
        for row in output["calculated_metrics"]:
            metric = _calculated_metric(row, identities)
            metric_id, action = self.repository.insert_or_reuse_calculated_metric(cursor, metric)
            counts[f"metrics_{action}"] += 1
            metric_ids[row["calculation_key"]] = metric_id

        for row in output["intelligence_signals"]:
            signal = _intelligence_signal(row, output)
            signal_id, action = self.repository.insert_or_reuse_intelligence_signal(cursor, signal)
            counts[f"signals_{action}"] += 1
            for local_review_id in row["supporting_review_ids"]:
                link = _review_evidence_link(signal_id, local_review_id, identities)
                _, link_action = self.repository.insert_or_reuse_signal_evidence(cursor, link)
                counts[f"evidence_links_{link_action}"] += 1
            for metric_key in row["supporting_calculated_metric_keys"]:
                link = _metric_evidence_link(signal_id, metric_key, metric_ids)
                _, link_action = self.repository.insert_or_reuse_signal_evidence(cursor, link)
                counts[f"evidence_links_{link_action}"] += 1
        summary = PersistenceSummary(**counts)
        if expected_plan is not None:
            if not expected_plan.valid:
                raise ValueError("cannot persist an intelligence plan containing conflicts")
            if summary != expected_plan.expected:
                raise RuntimeError(
                    f"persistence result changed after preflight: expected {expected_plan.expected}, got {summary}"
                )
        _validate_summary_totals(summary, output)
        return summary

    def plan(
        self,
        cursor: Any,
        output: dict[str, Any],
        identities: AnalysisIdentityMap,
        *,
        lock: bool = False,
    ) -> PersistencePlan:
        validate_persistence_manifest(output)
        counts = defaultdict_int()
        conflicts: list[str] = []
        analysis_ids: dict[str, int] = {}
        for row in output["sentiment_results"]:
            review_db_id = _required(identities.review_ids, row["review_id"], "review")
            record = _review_analysis(row, review_db_id, output)
            inspection = self.repository.inspect_review_analysis(
                cursor, record, lock=lock
            )
            _record_plan_action(
                counts,
                "review_analyses",
                inspection.action,
                inspection.differing_fields,
                f"review_analysis:{row['review_id']}",
                conflicts,
            )
            if inspection.action == "reuse":
                analysis_ids[row["review_id"]] = int(inspection.record_id)
            for theme_code in row["theme_codes"]:
                taxonomy_id = _required(
                    identities.taxonomy_term_ids,
                    THEME_TO_GOVERNED_TERM[theme_code],
                    "taxonomy term",
                )
                if inspection.action == "conflict":
                    continue
                if inspection.action == "create":
                    counts["theme_assignments_inserted"] += 1
                    continue
                assignment = _theme_assignment(
                    row,
                    review_db_id,
                    analysis_ids[row["review_id"]],
                    taxonomy_id,
                    output,
                )
                assignment_inspection = self.repository.inspect_theme_assignment(
                    cursor, assignment, lock=lock
                )
                _record_plan_action(
                    counts,
                    "theme_assignments",
                    assignment_inspection.action,
                    assignment_inspection.differing_fields,
                    f"theme_assignment:{row['review_id']}:{theme_code}",
                    conflicts,
                )

        metric_ids: dict[str, int] = {}
        for row in output["calculated_metrics"]:
            metric = _calculated_metric(row, identities)
            inspection = self.repository.inspect_calculated_metric(
                cursor, metric, lock=lock
            )
            _record_plan_action(
                counts,
                "metrics",
                inspection.action,
                inspection.differing_fields,
                f"calculated_metric:{row['calculation_key']}",
                conflicts,
            )
            if inspection.action == "reuse":
                metric_ids[row["calculation_key"]] = int(inspection.record_id)

        for row in output["intelligence_signals"]:
            signal = _intelligence_signal(row, output)
            inspection = self.repository.inspect_intelligence_signal(
                cursor, signal, lock=lock
            )
            _record_plan_action(
                counts,
                "signals",
                inspection.action,
                inspection.differing_fields,
                f"intelligence_signal:{row['signal_key']}",
                conflicts,
            )
            link_count = len(row["supporting_review_ids"]) + len(
                row["supporting_calculated_metric_keys"]
            )
            if inspection.action == "create":
                counts["evidence_links_inserted"] += link_count
                continue
            if inspection.action == "conflict":
                continue
            signal_id = int(inspection.record_id)
            for local_review_id in row["supporting_review_ids"]:
                link = _review_evidence_link(signal_id, local_review_id, identities)
                link_inspection = self.repository.inspect_signal_evidence(
                    cursor, link, lock=lock
                )
                _record_plan_action(
                    counts,
                    "evidence_links",
                    link_inspection.action,
                    link_inspection.differing_fields,
                    f"signal_review_link:{row['signal_key']}:{local_review_id}",
                    conflicts,
                )
            for metric_key in row["supporting_calculated_metric_keys"]:
                if metric_key not in metric_ids:
                    # A newly-created metric has no ID yet; its link must be new.
                    counts["evidence_links_inserted"] += 1
                    continue
                link = _metric_evidence_link(signal_id, metric_key, metric_ids)
                link_inspection = self.repository.inspect_signal_evidence(
                    cursor, link, lock=lock
                )
                _record_plan_action(
                    counts,
                    "evidence_links",
                    link_inspection.action,
                    link_inspection.differing_fields,
                    f"signal_metric_link:{row['signal_key']}:{metric_key}",
                    conflicts,
                )
        expected = PersistenceSummary(**counts)
        if not conflicts:
            _validate_summary_totals(expected, output)
        return PersistencePlan(expected=expected, conflicts=tuple(conflicts))


def defaultdict_int() -> dict[str, int]:
    return {
        "review_analyses_inserted": 0,
        "review_analyses_reused": 0,
        "theme_assignments_inserted": 0,
        "theme_assignments_reused": 0,
        "metrics_inserted": 0,
        "metrics_reused": 0,
        "signals_inserted": 0,
        "signals_reused": 0,
        "evidence_links_inserted": 0,
        "evidence_links_reused": 0,
    }


def _review_analysis(
    row: dict[str, Any], review_db_id: int, output: dict[str, Any]
) -> DeterministicReviewAnalysis:
    return DeterministicReviewAnalysis(
        review_id=review_db_id,
        overall_sentiment=row["classification"],
        rating_used=row["rating_used"],
        rating_evidence_type=RatingEvidenceType(row["rating_evidence_type"]),
        analysis_version=row["analysis_version"],
        analyzed_at=_timestamp(output),
        analysis_metadata={
            "local_evidence_id": row["review_id"],
            "theme_codes": row["theme_codes"],
            "taxonomy_version": output["analysis_metadata"]["taxonomy_rule_version"],
        },
    )


def _theme_assignment(
    row: dict[str, Any],
    review_db_id: int,
    analysis_id: int,
    taxonomy_id: int,
    output: dict[str, Any],
) -> DeterministicThemeAssignment:
    return DeterministicThemeAssignment(
        review_id=review_db_id,
        review_analysis_id=analysis_id,
        taxonomy_term_id=taxonomy_id,
        theme_sentiment=row["classification"],
        classified_at=_timestamp(output),
    )


def _intelligence_signal(
    row: dict[str, Any], output: dict[str, Any]
) -> DeterministicIntelligenceSignal:
    return DeterministicIntelligenceSignal(
        signal_key=row["signal_key"],
        signal_type=row["signal_type"],
        signal_title=row["title"],
        signal_description=row["description"],
        generation_version=row["analysis_version"],
        generated_at=_timestamp(output),
        supporting_metadata={
            "scope_type": row["scope_type"],
            "scope_reference": row["scope_reference"],
            "evidence_status": row["evidence_status"],
            "sample_size": row["sample_size"],
            "evidence_count": row["evidence_count"],
        },
    )


def _review_evidence_link(
    signal_id: int, local_review_id: str, identities: AnalysisIdentityMap
) -> SignalEvidenceLink:
    return SignalEvidenceLink(
        intelligence_signal_id=signal_id,
        evidence_type=SignalEvidenceType.REVIEW,
        review_id=_required(identities.review_ids, local_review_id, "review"),
    )


def _metric_evidence_link(
    signal_id: int, metric_key: str, metric_ids: dict[str, int]
) -> SignalEvidenceLink:
    return SignalEvidenceLink(
        intelligence_signal_id=signal_id,
        evidence_type=SignalEvidenceType.CALCULATED_METRIC,
        calculated_metric_id=metric_ids[metric_key],
    )


def _record_plan_action(
    counts: dict[str, int],
    entity: str,
    action: str,
    differing_fields: tuple[str, ...],
    key: str,
    conflicts: list[str],
) -> None:
    if action == "create":
        counts[f"{entity}_inserted"] += 1
    elif action == "reuse":
        counts[f"{entity}_reused"] += 1
    else:
        conflicts.append(
            f"{key} differs in fields: {', '.join(differing_fields) or 'unknown'}"
        )


def _validate_summary_totals(
    summary: PersistenceSummary, output: dict[str, Any]
) -> None:
    expected = {
        "review_analyses": len(output["sentiment_results"]),
        "theme_assignments": sum(
            len(row["theme_codes"]) for row in output["sentiment_results"]
        ),
        "metrics": len(output["calculated_metrics"]),
        "signals": len(output["intelligence_signals"]),
        "evidence_links": sum(
            len(row["supporting_review_ids"])
            + len(row["supporting_calculated_metric_keys"])
            for row in output["intelligence_signals"]
        ),
    }
    for entity, expected_count in expected.items():
        actual = getattr(summary, f"{entity}_inserted") + getattr(
            summary, f"{entity}_reused"
        )
        if actual != expected_count:
            raise RuntimeError(
                f"{entity} persistence count mismatch: expected {expected_count}, got {actual}"
            )


def _calculated_metric(row: dict[str, Any], identities: AnalysisIdentityMap) -> CalculatedMetric:
    scope_type = row["scope_type"]
    kwargs: dict[str, Any] = {"scope_reference": row["scope_reference"]}
    if scope_type == "brand":
        kwargs = {"brand_id": _required(identities.brand_ids, row["scope_reference"], "brand")}
        db_scope = MetricScopeType.BRAND
    elif scope_type == "category":
        kwargs = {"category_id": _required(identities.category_ids, row["scope_reference"], "category")}
        db_scope = MetricScopeType.CATEGORY
    elif scope_type == "product_sku":
        kwargs = {"product_sku_id": _required(identities.product_sku_ids, row["scope_reference"], "product SKU")}
        db_scope = MetricScopeType.PRODUCT_SKU
    elif scope_type == "dataset":
        db_scope = MetricScopeType.DATASET
    else:
        db_scope = MetricScopeType.CUSTOM
    return CalculatedMetric(
        calculation_key=row["calculation_key"],
        metric_code=row["metric_code"],
        metric_name=row["metric_name"],
        scope_type=db_scope,
        numeric_value=Decimal(str(row["numeric_value"])),
        metric_unit=row["unit"],
        numerator=Decimal(str(row["numerator"])) if row["numerator"] is not None else None,
        denominator=Decimal(str(row["denominator"])) if row["denominator"] is not None else None,
        sample_size=row["sample_size"],
        calculation_method=row["calculation_method"],
        calculation_version=row["calculation_version"],
        measurement_period_start=(
            date.fromisoformat(row["measurement_period"]["start"])
            if row["measurement_period"]["start"]
            else None
        ),
        measurement_period_end=(
            date.fromisoformat(row["measurement_period"]["end"])
            if row["measurement_period"]["end"]
            else None
        ),
        calculated_at=datetime.fromisoformat(row["calculated_at"].replace("Z", "+00:00")),
        calculation_metadata={
            "evidence_review_ids": row["evidence_review_ids"],
            "rating_evidence_distribution": row["rating_evidence_distribution"],
            "logical_scope_type": row["scope_type"],
            "logical_scope_reference": row["scope_reference"],
        },
        **kwargs,
    )


def _timestamp(output: dict[str, Any]) -> datetime:
    return datetime.fromisoformat(output["analysis_metadata"]["execution_timestamp"].replace("Z", "+00:00"))


def _required(mapping: dict[str, int], key: str, entity: str) -> int:
    try:
        return mapping[key]
    except KeyError as exc:
        raise ValueError(f"missing database identity for {entity}: {key}") from exc
