from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Any, Protocol, Sequence

from pydantic import BaseModel, ConfigDict, Field, model_validator
from pydantic_core import to_jsonable_python

from config.settings import Settings
from src.database.connection import AzureSqlConnectionFactory
from src.models.intelligence_v2 import OpportunityRecommendation


class PortfolioPersistenceConflict(RuntimeError):
    pass


@dataclass(frozen=True)
class RecordReference:
    entity_type: str
    natural_key: str


@dataclass(frozen=True)
class PersistenceItem:
    entity_type: str
    natural_key: str
    material_sha256: bytes
    payload: dict[str, Any]


@dataclass(frozen=True)
class PortfolioIdentityMap:
    evidence_dataset_id: int
    review_ids: dict[str, int]
    product_sku_ids: dict[str, int]
    product_ids: dict[str, int]
    brand_ids: dict[str, int]
    category_ids: dict[str, int]
    source_ids: dict[str, int]
    comparison_set_id: int | None = None
    taxonomy_term_ids: dict[str, int] = field(default_factory=dict)


class RecommendationEventInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, frozen=True)

    event_key: str = Field(min_length=1, max_length=500)
    opportunity_key: str = Field(min_length=1, max_length=500)
    event_type: str
    from_status: str | None = None
    to_status: str
    event_text: str | None = None
    actor: str = Field(min_length=1, max_length=200)
    occurred_at: datetime

    @model_validator(mode="after")
    def validate_event(self) -> "RecommendationEventInput":
        statuses = {"candidate", "under_review", "approved", "rejected"}
        if self.to_status not in statuses or (self.from_status and self.from_status not in statuses):
            raise ValueError("unsupported recommendation status")
        if self.event_type not in {"created", "submitted", "approved", "rejected", "reopened", "owner_assigned", "finalized"}:
            raise ValueError("unsupported recommendation event_type")
        if self.event_type in {"approved", "finalized"} and not self.event_text:
            raise ValueError("approved/finalized events require human-approved recommendation text")
        required_status = {
            "created": "candidate", "submitted": "under_review", "approved": "approved",
            "finalized": "approved", "rejected": "rejected",
        }.get(self.event_type)
        if required_status is not None and self.to_status != required_status:
            raise ValueError(f"{self.event_type} event requires to_status={required_status}")
        return self


@dataclass(frozen=True)
class PersistenceInspection:
    action: str
    record_id: int | None = None
    stored_sha256: bytes | None = None


@dataclass(frozen=True)
class PortfolioPersistencePlan:
    create_count: int
    reuse_count: int
    conflicts: tuple[str, ...]
    entity_counts: dict[str, dict[str, int]]

    @property
    def valid(self) -> bool:
        return not self.conflicts


@dataclass(frozen=True)
class PortfolioPersistenceSummary:
    created: int
    reused: int
    entity_counts: dict[str, dict[str, int]]


@dataclass(frozen=True)
class TableSpec:
    table: str
    id_column: str
    key_column: str
    columns: tuple[str, ...]


TABLE_SPECS: dict[str, TableSpec] = {
    "analysis_run": TableSpec("intelligence_analysis_runs", "intelligence_analysis_run_id", "run_key", ("evidence_dataset_id","comparison_set_id","analysis_version","calculation_version","taxonomy_version","sentiment_method","theme_method","language_method","signal_method","ranking_method","timeframe_start","timeframe_end","date_basis","run_status","input_review_count","input_content_sha256","completed_at")),
    "review_intelligence": TableSpec("v2_review_intelligence", "v2_review_intelligence_id", "review_intelligence_key", ("intelligence_analysis_run_id","evidence_dataset_id","review_id","product_sku_id","scope_type","scope_key","normalized_rating_5","rating_sentiment","text_sentiment","effective_sentiment","analysis_method","method_version","ai_provider","ai_model","prompt_version","confidence_score","review_state","timeframe_start","timeframe_end","date_basis","sample_size","denominator","evidence_sufficiency")),
    "theme_assignment": TableSpec("v2_review_theme_assignments", "v2_review_theme_assignment_id", "theme_assignment_key", ("intelligence_analysis_run_id","evidence_dataset_id","review_id","product_sku_id","scope_type","scope_key","taxonomy_term_id","theme_code","theme_name","theme_sentiment","assignment_method","method_version","taxonomy_version","ai_provider","ai_model","prompt_version","confidence_score","review_state","timeframe_start","timeframe_end","date_basis","sample_size","denominator","evidence_sufficiency")),
    "metric": TableSpec("v2_calculated_metrics", "v2_calculated_metric_id", "metric_key", ("intelligence_analysis_run_id","evidence_dataset_id","scope_type","scope_key","brand_id","category_id","product_id","product_sku_id","source_id","metric_code","numeric_value","metric_unit","numerator","denominator","sample_size","evidence_sufficiency","timeframe_start","timeframe_end","date_basis","calculation_method","method_version")),
    "metric_review": TableSpec("v2_metric_review_evidence", "v2_metric_review_evidence_id", "metric_review_evidence_key", ("intelligence_analysis_run_id","v2_calculated_metric_id","review_id")),
    "negative_driver": TableSpec("v2_negative_drivers", "v2_negative_driver_id", "negative_driver_key", ("intelligence_analysis_run_id","evidence_dataset_id","scope_type","scope_key","brand_id","category_id","product_id","product_sku_id","driver_code","driver_name","affected_review_count","denominator","percentage","sample_size","evidence_sufficiency","timeframe_start","timeframe_end","date_basis","calculation_method","method_version")),
    "negative_driver_source": TableSpec("v2_negative_driver_sources", "v2_negative_driver_source_id", "negative_driver_source_key", ("intelligence_analysis_run_id","v2_negative_driver_id","source_id","affected_review_count")),
    "customer_language": TableSpec("v2_customer_language", "v2_customer_language_id", "customer_language_key", ("intelligence_analysis_run_id","evidence_dataset_id","scope_type","scope_key","product_sku_id","brand_id","source_id","phrase","normalized_phrase","occurrence_count","review_count","denominator","percentage","sentiment","theme_code","sample_size","evidence_sufficiency","timeframe_start","timeframe_end","date_basis","extraction_method","method_version","display_safety_status","review_state","ai_provider","ai_model","prompt_version","confidence_score")),
    "customer_language_review": TableSpec("v2_customer_language_reviews", "v2_customer_language_review_id", "customer_language_review_key", ("intelligence_analysis_run_id","v2_customer_language_id","review_id","is_representative")),
    "product_ranking": TableSpec("v2_product_rankings", "v2_product_ranking_id", "product_ranking_key", ("intelligence_analysis_run_id","evidence_dataset_id","scope_type","scope_key","product_id","metric_code","metric_value","rank_value","bottom_rank_value","sample_size","rated_review_count","source_count","eligibility","eligibility_reason","evidence_sufficiency","timeframe_start","timeframe_end","date_basis","ranking_method","method_version")),
    "signal": TableSpec("v2_intelligence_signals", "v2_intelligence_signal_id", "signal_key", ("intelligence_analysis_run_id","evidence_dataset_id","scope_type","scope_key","brand_id","category_id","product_id","product_sku_id","source_id","signal_type","signal_definition","direction","magnitude","magnitude_unit","sample_size","denominator","evidence_sufficiency","timeframe_start","timeframe_end","date_basis","calculation_method","method_version","ai_provider","ai_model","prompt_version","confidence_score","review_state")),
    "signal_metric": TableSpec("v2_signal_metrics", "v2_signal_metric_id", "signal_metric_key", ("intelligence_analysis_run_id","v2_intelligence_signal_id","v2_calculated_metric_id")),
    "signal_review": TableSpec("v2_signal_reviews", "v2_signal_review_id", "signal_review_key", ("intelligence_analysis_run_id","v2_intelligence_signal_id","review_id")),
    "opportunity": TableSpec("v2_opportunity_candidates", "v2_opportunity_candidate_id", "opportunity_key", ("intelligence_analysis_run_id","evidence_dataset_id","scope_type","scope_key","reporting_month","opportunity","rationale","proposed_recommendation","draft_method","approval_status","approved_by","approved_at","final_recommendation","owner","sample_size","denominator","evidence_sufficiency","timeframe_start","timeframe_end","date_basis","method_version","ai_provider","ai_model","prompt_version","confidence_score")),
    "opportunity_signal": TableSpec("v2_opportunity_signals", "v2_opportunity_signal_id", "opportunity_signal_key", ("intelligence_analysis_run_id","v2_opportunity_candidate_id","v2_intelligence_signal_id")),
    "recommendation_event": TableSpec("v2_recommendation_events", "v2_recommendation_event_id", "recommendation_event_key", ("intelligence_analysis_run_id","v2_opportunity_candidate_id","event_type","from_status","to_status","event_text","actor","occurred_at")),
}

ENTITY_ORDER = tuple(TABLE_SPECS)


class PersistenceStore(Protocol):
    def inspect(self, item: PersistenceItem, *, lock: bool = False) -> PersistenceInspection: ...
    def insert(self, item: PersistenceItem, resolved_payload: dict[str, Any]) -> int: ...


class InMemoryPortfolioPersistenceStore:
    def __init__(self) -> None:
        self.records: dict[tuple[str, str], tuple[int, bytes, dict[str, Any]]] = {}
        self.next_id = 1

    def inspect(self, item: PersistenceItem, *, lock: bool = False) -> PersistenceInspection:
        stored = self.records.get((item.entity_type, item.natural_key))
        if stored is None:
            return PersistenceInspection("create")
        record_id, material_sha, _ = stored
        return PersistenceInspection("reuse" if material_sha == item.material_sha256 else "conflict", record_id, material_sha)

    def inspect_many(self, items: Sequence[PersistenceItem], *, lock: bool = False) -> dict[str, PersistenceInspection]:
        return {item.natural_key: self.inspect(item, lock=lock) for item in items}

    def insert(self, item: PersistenceItem, resolved_payload: dict[str, Any]) -> int:
        inspection = self.inspect(item)
        if inspection.action == "conflict":
            raise PortfolioPersistenceConflict(f"material payload conflict: {item.entity_type}:{item.natural_key}")
        if inspection.action == "reuse":
            return int(inspection.record_id)
        record_id = self.next_id
        self.next_id += 1
        self.records[(item.entity_type, item.natural_key)] = (record_id, item.material_sha256, resolved_payload)
        return record_id


class SqlPortfolioPersistenceStore:
    def __init__(self, cursor: Any) -> None:
        self.cursor = cursor

    def inspect(self, item: PersistenceItem, *, lock: bool = False) -> PersistenceInspection:
        spec = TABLE_SPECS[item.entity_type]
        hint = " WITH (UPDLOCK, HOLDLOCK)" if lock else ""
        row = self.cursor.execute(
            f"SELECT {spec.id_column}, material_sha256 FROM dbo.{spec.table}{hint} WHERE {spec.key_column} = ?",
            item.natural_key,
        ).fetchone()
        if row is None:
            return PersistenceInspection("create")
        stored_sha = bytes(row[1])
        return PersistenceInspection("reuse" if stored_sha == item.material_sha256 else "conflict", int(row[0]), stored_sha)

    def inspect_many(self, items: Sequence[PersistenceItem], *, lock: bool = False) -> dict[str, PersistenceInspection]:
        if not items:
            return {}
        entity_types = {item.entity_type for item in items}
        if len(entity_types) != 1:
            raise ValueError("set-based inspection requires one entity type per batch")
        spec = TABLE_SPECS[next(iter(entity_types))]
        hint = " WITH (UPDLOCK, HOLDLOCK)" if lock else ""
        stored: dict[str, tuple[int, bytes]] = {}
        for offset in range(0, len(items), 500):
            chunk = items[offset:offset + 500]
            placeholders = ",".join("?" for _ in chunk)
            rows = self.cursor.execute(
                f"SELECT {spec.key_column}, {spec.id_column}, material_sha256 FROM dbo.{spec.table}{hint} WHERE {spec.key_column} IN ({placeholders})",
                *(item.natural_key for item in chunk),
            ).fetchall()
            stored.update({str(row[0]): (int(row[1]), bytes(row[2])) for row in rows})
        output: dict[str, PersistenceInspection] = {}
        for item in items:
            row = stored.get(item.natural_key)
            output[item.natural_key] = (
                PersistenceInspection("create") if row is None else
                PersistenceInspection("reuse" if row[1] == item.material_sha256 else "conflict", row[0], row[1])
            )
        return output

    def insert(self, item: PersistenceItem, resolved_payload: dict[str, Any]) -> int:
        inspection = self.inspect(item, lock=True)
        if inspection.action == "conflict":
            raise PortfolioPersistenceConflict(f"material payload conflict: {item.entity_type}:{item.natural_key}")
        if inspection.action == "reuse":
            return int(inspection.record_id)
        spec = TABLE_SPECS[item.entity_type]
        columns = (spec.key_column, *spec.columns, "material_sha256")
        values = (item.natural_key, *(resolved_payload[column] for column in spec.columns), item.material_sha256)
        placeholders = ",".join("?" for _ in columns)
        row = self.cursor.execute(
            f"SET NOCOUNT ON; INSERT INTO dbo.{spec.table} ({','.join(columns)}) VALUES ({placeholders}); SELECT CAST(SCOPE_IDENTITY() AS BIGINT);",
            *values,
        ).fetchone()
        if row is None or row[0] is None:
            raise RuntimeError(f"insert did not return an identity: {item.entity_type}")
        return int(row[0])

    def insert_many(self, items: Sequence[PersistenceItem], payloads: Sequence[dict[str, Any]]) -> dict[str, int]:
        if not items:
            return {}
        entity_types = {item.entity_type for item in items}
        if len(entity_types) != 1 or len(items) != len(payloads):
            raise ValueError("bulk insertion requires aligned items for one entity type")
        spec = TABLE_SPECS[next(iter(entity_types))]
        columns = (spec.key_column, *spec.columns, "material_sha256")
        placeholders = ",".join("?" for _ in columns)
        values = [
            (item.natural_key, *(payload[column] for column in spec.columns), item.material_sha256)
            for item, payload in zip(items, payloads, strict=True)
        ]
        if hasattr(self.cursor, "fast_executemany"):
            self.cursor.fast_executemany = True
        self.cursor.executemany(
            f"INSERT INTO dbo.{spec.table} ({','.join(columns)}) VALUES ({placeholders})",
            values,
        )
        inspections = self.inspect_many(items, lock=True)
        missing = [item.natural_key for item in items if inspections[item.natural_key].action != "reuse"]
        if missing:
            raise RuntimeError(f"bulk insert verification failed for {len(missing)} {next(iter(entity_types))} rows")
        return {key: int(value.record_id) for key, value in inspections.items()}


def build_persistence_manifest(
    result: dict[str, Any],
    identities: PortfolioIdentityMap,
    *,
    opportunities: Sequence[OpportunityRecommendation] = (),
    recommendation_events: Sequence[RecommendationEventInput] = (),
    completed_at: datetime | None = None,
) -> tuple[PersistenceItem, ...]:
    metadata = result["analysis_metadata"]
    content_sha = _sha(result)
    run_key = _run_key(metadata, content_sha)
    run_ref = RecordReference("analysis_run", run_key)
    items: list[PersistenceItem] = []
    items.append(_item("analysis_run", run_key, {
        "evidence_dataset_id": identities.evidence_dataset_id,
        "comparison_set_id": identities.comparison_set_id,
        "analysis_version": metadata["engine_version"], "calculation_version": metadata["calculation_version"],
        "taxonomy_version": metadata["theme_taxonomy_version"], "sentiment_method": metadata["sentiment_method"],
        "theme_method": metadata["theme_method"], "language_method": metadata["language_method"],
        "signal_method": metadata["signal_method"], "ranking_method": metadata["ranking_method"],
        "timeframe_start": metadata["timeframe_start"], "timeframe_end": metadata["timeframe_end"],
        "date_basis": metadata["date_basis"], "run_status": "completed",
        "input_review_count": result["population"]["captured_review_count"], "input_content_sha256": content_sha,
        "completed_at": completed_at or datetime.now(timezone.utc),
    }, hash_exclusions={"completed_at"}))

    review_context = {row["review_id"]: row for row in result["review_identities"]}
    sentiments = {row.review_id: row for row in result["sentiment_results"]}
    theme_names = {row["theme_code"]: row["theme_name"] for row in result["theme_taxonomy"]}
    common_run = {"intelligence_analysis_run_id": run_ref, "evidence_dataset_id": identities.evidence_dataset_id}

    for local_review_id, sentiment in sorted(sentiments.items()):
        context = review_context[local_review_id]
        key = _natural("review", run_key, local_review_id)
        items.append(_item("review_intelligence", key, {**common_run, "review_id": _required(identities.review_ids, local_review_id, "review"), "product_sku_id": _required(identities.product_sku_ids, context["sku_key"], "SKU"), "scope_type": "review", "scope_key": local_review_id, "normalized_rating_5": sentiment.normalized_rating_5, "rating_sentiment": sentiment.rating_sentiment.value, "text_sentiment": sentiment.text_sentiment.value, "effective_sentiment": sentiment.effective_sentiment.value, "analysis_method": sentiment.method_key, "method_version": sentiment.method_version, "ai_provider": None, "ai_model": None, "prompt_version": None, "confidence_score": sentiment.confidence_score, "review_state": "approved_rule", "timeframe_start": metadata["timeframe_start"], "timeframe_end": metadata["timeframe_end"], "date_basis": metadata["date_basis"], "sample_size": 1, "denominator": Decimal(1), "evidence_sufficiency": "direct_evidence"}))

    for assignment in result["theme_assignments"]:
        local_review_id = assignment["review_id"]
        context = review_context[local_review_id]
        for code in assignment["theme_codes"]:
            key = _natural("theme", run_key, local_review_id, code)
            items.append(_item("theme_assignment", key, {**common_run, "review_id": _required(identities.review_ids, local_review_id, "review"), "product_sku_id": _required(identities.product_sku_ids, context["sku_key"], "SKU"), "scope_type": "review", "scope_key": local_review_id, "taxonomy_term_id": identities.taxonomy_term_ids.get(code), "theme_code": code, "theme_name": theme_names[code], "theme_sentiment": sentiments[local_review_id].effective_sentiment.value, "assignment_method": assignment["method"], "method_version": metadata["engine_version"], "taxonomy_version": assignment["taxonomy_version"], "ai_provider": None, "ai_model": None, "prompt_version": None, "confidence_score": None, "review_state": "approved_rule", "timeframe_start": metadata["timeframe_start"], "timeframe_end": metadata["timeframe_end"], "date_basis": metadata["date_basis"], "sample_size": 1, "denominator": Decimal(1), "evidence_sufficiency": "direct_evidence"}))

    metric_refs: dict[str, RecordReference] = {}
    drillthrough_metric_keys = {
        metric_key
        for signal in result["signals"]
        for metric_key in signal.supporting_metric_keys
    }
    for metric in result["calculated_metrics"]:
        source_metric_key = metric["metric_key"]
        key = _natural("metric", run_key, source_metric_key)
        metric_refs[source_metric_key] = RecordReference("metric", key)
        scope_ids = _scope_ids(metric["scope_type"], metric["scope_key"], identities)
        items.append(_item("metric", key, {**common_run, "scope_type": metric["scope_type"], "scope_key": metric["scope_key"], **scope_ids, "metric_code": metric["metric_code"], "numeric_value": metric["numeric_value"], "metric_unit": metric["unit"], "numerator": metric["numerator"], "denominator": metric["denominator"], "sample_size": metric["sample_size"], "evidence_sufficiency": metric["evidence_sufficiency"], "timeframe_start": metric["timeframe_start"], "timeframe_end": metric["timeframe_end"], "date_basis": metric["date_basis"], "calculation_method": metric["calculation_method"], "method_version": metric["calculation_version"]}))
        if source_metric_key in drillthrough_metric_keys:
            for local_review_id in metric["evidence_review_ids"]:
                bridge_key = _natural("metric-review", key, local_review_id)
                items.append(_item("metric_review", bridge_key, {"intelligence_analysis_run_id": run_ref, "v2_calculated_metric_id": metric_refs[source_metric_key], "review_id": _required(identities.review_ids, local_review_id, "review")}))

    for driver in result["negative_drivers"]:
        key = _natural("driver", run_key, driver["scope_type"], driver["scope_key"], driver["driver_code"])
        ref = RecordReference("negative_driver", key)
        scope_ids = _scope_ids(driver["scope_type"], driver["scope_key"], identities)
        rows = driver["denominator_negative_or_mixed_reviews"]
        sufficiency = "eligible" if driver["affected_review_count"] >= 3 and rows >= 5 else "directional" if rows >= 3 else "insufficient"
        items.append(_item("negative_driver", key, {**common_run, "scope_type": driver["scope_type"], "scope_key": driver["scope_key"], "brand_id": scope_ids["brand_id"], "category_id": scope_ids["category_id"], "product_id": scope_ids["product_id"], "product_sku_id": scope_ids["product_sku_id"], "driver_code": driver["driver_code"], "driver_name": driver["driver_name"], "affected_review_count": driver["affected_review_count"], "denominator": rows, "percentage": driver["percentage"], "sample_size": rows, "evidence_sufficiency": sufficiency, "timeframe_start": driver["timeframe_start"], "timeframe_end": driver["timeframe_end"], "date_basis": driver["date_basis"], "calculation_method": driver["calculation_method"], "method_version": driver["calculation_version"]}))
        for source_key, count in sorted(driver["source_distribution"].items()):
            bridge_key = _natural("driver-source", key, source_key)
            items.append(_item("negative_driver_source", bridge_key, {"intelligence_analysis_run_id": run_ref, "v2_negative_driver_id": ref, "source_id": _required(identities.source_ids, source_key, "source"), "affected_review_count": count}))

    for language in result["customer_language"]:
        key = _natural("language", run_key, language.brand_key, language.sku_key, language.source_key, language.normalized_phrase, language.sentiment.value, language.theme_code)
        ref = RecordReference("customer_language", key)
        items.append(_item("customer_language", key, {**common_run, "scope_type": "product_sku", "scope_key": language.sku_key, "product_sku_id": _required(identities.product_sku_ids, language.sku_key, "SKU"), "brand_id": _required(identities.brand_ids, language.brand_key, "brand"), "source_id": _required(identities.source_ids, language.source_key, "source"), "phrase": language.phrase, "normalized_phrase": language.normalized_phrase, "occurrence_count": language.occurrence_count, "review_count": language.review_count, "denominator": language.denominator, "percentage": language.percentage, "sentiment": language.sentiment.value, "theme_code": language.theme_code, "sample_size": language.sample_size, "evidence_sufficiency": language.evidence_sufficiency.value, "timeframe_start": language.period_start, "timeframe_end": language.period_end, "date_basis": metadata["date_basis"], "extraction_method": language.extraction_method, "method_version": language.extraction_version, "display_safety_status": language.display_safety_status, "review_state": language.review_status, "ai_provider": None, "ai_model": None, "prompt_version": None, "confidence_score": None}))
        for index, local_review_id in enumerate(language.review_ids):
            bridge_key = _natural("language-review", key, local_review_id)
            items.append(_item("customer_language_review", bridge_key, {"intelligence_analysis_run_id": run_ref, "v2_customer_language_id": ref, "review_id": _required(identities.review_ids, local_review_id, "review"), "is_representative": index < 3}))

    for ranking in result["product_rankings"]:
        key = _natural("ranking", run_key, ranking.product_key, ranking.metric_code)
        items.append(_item("product_ranking", key, {**common_run, "scope_type": "product", "scope_key": ranking.product_key, "product_id": _required(identities.product_ids, ranking.product_key, "product"), "metric_code": ranking.metric_code, "metric_value": ranking.metric_value, "rank_value": ranking.rank, "bottom_rank_value": ranking.bottom_rank, "sample_size": ranking.sample_size, "rated_review_count": ranking.rated_review_count, "source_count": ranking.source_count, "eligibility": ranking.eligibility.value, "eligibility_reason": ranking.reason_ineligible, "evidence_sufficiency": ranking.eligibility.value, "timeframe_start": ranking.timeframe_start, "timeframe_end": ranking.timeframe_end, "date_basis": metadata["date_basis"], "ranking_method": metadata["ranking_method"], "method_version": ranking.method_version}))

    signal_refs: dict[str, RecordReference] = {}
    for signal in result["signals"]:
        source_signal_key = signal.signal_key
        key = _natural("signal", run_key, source_signal_key)
        signal_refs[source_signal_key] = RecordReference("signal", key)
        signal_scope_ids = _scope_ids(signal.scope_type, signal.scope_key, identities)
        items.append(_item("signal", key, {**common_run, "scope_type": signal.scope_type, "scope_key": signal.scope_key, **signal_scope_ids, "signal_type": signal.signal_type, "signal_definition": signal.definition, "direction": signal.direction, "magnitude": signal.magnitude, "magnitude_unit": signal.magnitude_unit, "sample_size": signal.sample_size, "denominator": signal.denominator, "evidence_sufficiency": signal.evidence_sufficiency.value, "timeframe_start": signal.timeframe_start, "timeframe_end": signal.timeframe_end, "date_basis": metadata["date_basis"], "calculation_method": signal.calculation_method, "method_version": signal.method_version, "ai_provider": None, "ai_model": None, "prompt_version": None, "confidence_score": None, "review_state": "approved_rule"}))
        for metric_key in signal.supporting_metric_keys:
            bridge_key = _natural("signal-metric", key, metric_key)
            items.append(_item("signal_metric", bridge_key, {"intelligence_analysis_run_id": run_ref, "v2_intelligence_signal_id": signal_refs[source_signal_key], "v2_calculated_metric_id": metric_refs[metric_key]}))
        for local_review_id in signal.supporting_review_ids:
            bridge_key = _natural("signal-review", key, local_review_id)
            items.append(_item("signal_review", bridge_key, {"intelligence_analysis_run_id": run_ref, "v2_intelligence_signal_id": signal_refs[source_signal_key], "review_id": _required(identities.review_ids, local_review_id, "review")}))

    opportunity_refs: dict[str, RecordReference] = {}
    signal_lookup = {signal.signal_key: signal for signal in result["signals"]}
    for opportunity in opportunities:
        if opportunity.approval_status.value != "candidate" or opportunity.final_recommendation is not None:
            raise ValueError("opportunities persist as immutable candidates; approvals/final text require recommendation events")
        source_opportunity_key = opportunity.opportunity_key
        key = _natural("opportunity", run_key, source_opportunity_key)
        opportunity_refs[source_opportunity_key] = RecordReference("opportunity", key)
        linked = [signal_lookup[value] for value in opportunity.supporting_signal_ids]
        primary = linked[0] if linked else None
        items.append(_item("opportunity", key, {**common_run, "scope_type": primary.scope_type if primary else "custom", "scope_key": primary.scope_key if primary else key, "reporting_month": opportunity.reporting_month, "opportunity": opportunity.opportunity, "rationale": opportunity.rationale, "proposed_recommendation": opportunity.proposed_recommendation, "draft_method": opportunity.draft_method, "approval_status": opportunity.approval_status.value, "approved_by": opportunity.approver, "approved_at": None, "final_recommendation": opportunity.final_recommendation, "owner": opportunity.owner, "sample_size": primary.sample_size if primary else 0, "denominator": primary.denominator if primary else None, "evidence_sufficiency": primary.evidence_sufficiency.value if primary else "insufficient", "timeframe_start": primary.timeframe_start if primary else metadata["timeframe_start"], "timeframe_end": primary.timeframe_end if primary else metadata["timeframe_end"], "date_basis": metadata["date_basis"], "method_version": "opportunity-contract-v1", "ai_provider": None, "ai_model": None, "prompt_version": None, "confidence_score": None}))
        for signal_key in opportunity.supporting_signal_ids:
            bridge_key = _natural("opportunity-signal", key, signal_key)
            items.append(_item("opportunity_signal", bridge_key, {"intelligence_analysis_run_id": run_ref, "v2_opportunity_candidate_id": opportunity_refs[source_opportunity_key], "v2_intelligence_signal_id": signal_refs[signal_key]}))

    _validate_recommendation_history(recommendation_events, set(opportunity_refs))
    for event in recommendation_events:
        if event.opportunity_key not in opportunity_refs:
            raise KeyError(f"recommendation event references an opportunity outside this governed manifest: {event.opportunity_key}")
        event_key = _natural("recommendation-event", run_key, event.event_key)
        items.append(_item("recommendation_event", event_key, {"intelligence_analysis_run_id": run_ref, "v2_opportunity_candidate_id": opportunity_refs[event.opportunity_key], "event_type": event.event_type, "from_status": event.from_status, "to_status": event.to_status, "event_text": event.event_text, "actor": event.actor, "occurred_at": event.occurred_at}))

    _validate_manifest(items)
    return tuple(items)


class PortfolioPersistenceService:
    def plan(self, store: PersistenceStore, manifest: Sequence[PersistenceItem], *, lock: bool = False) -> PortfolioPersistencePlan:
        _validate_manifest(manifest)
        counts: dict[str, dict[str, int]] = {}
        conflicts: list[str] = []
        creates = reuses = 0
        for entity_type in ENTITY_ORDER:
            items = [item for item in manifest if item.entity_type == entity_type]
            inspections = _inspect_many(store, items, lock=lock)
            for item in items:
                inspection = inspections[item.natural_key]
                bucket = counts.setdefault(item.entity_type, {"create": 0, "reuse": 0, "conflict": 0})
                bucket[inspection.action] += 1
                if inspection.action == "create": creates += 1
                elif inspection.action == "reuse": reuses += 1
                else: conflicts.append(f"{item.entity_type}:{item.natural_key}")
        return PortfolioPersistencePlan(creates, reuses, tuple(conflicts), counts)

    def persist(self, store: PersistenceStore, manifest: Sequence[PersistenceItem], *, expected_plan: PortfolioPersistencePlan | None = None) -> PortfolioPersistenceSummary:
        plan = expected_plan or self.plan(store, manifest, lock=True)
        if not plan.valid:
            raise PortfolioPersistenceConflict(f"persistence conflicts: {list(plan.conflicts)}")
        resolved_ids: dict[tuple[str, str], int] = {}
        created = reused = 0
        entity_counts: dict[str, dict[str, int]] = {}
        for entity_type in ENTITY_ORDER:
            items = [item for item in manifest if item.entity_type == entity_type]
            inspections = _inspect_many(store, items, lock=True)
            conflicts = [item.natural_key for item in items if inspections[item.natural_key].action == "conflict"]
            if conflicts:
                raise PortfolioPersistenceConflict(f"payload changed after preflight: {entity_type}:{conflicts[0]}")
            create_items = [item for item in items if inspections[item.natural_key].action == "create"]
            create_payloads = [_resolve_payload(item.payload, resolved_ids) for item in create_items]
            inserted_ids = _insert_many(store, create_items, create_payloads)
            for item in items:
                inspection = inspections[item.natural_key]
                record_id = int(inspection.record_id) if inspection.action == "reuse" else inserted_ids[item.natural_key]
                if inspection.action == "reuse": reused += 1
                else: created += 1
                resolved_ids[(item.entity_type, item.natural_key)] = record_id
                bucket = entity_counts.setdefault(item.entity_type, {"created": 0, "reused": 0})
                bucket["created" if inspection.action == "create" else "reused"] += 1
        if (created, reused) != (plan.create_count, plan.reuse_count):
            raise RuntimeError("persistence outcome changed after governed preflight")
        return PortfolioPersistenceSummary(created, reused, entity_counts)


class PortfolioPersistenceRunner:
    def __init__(self, settings: Settings, *, connection_factory: Any | None = None, service: PortfolioPersistenceService | None = None) -> None:
        self.settings = settings
        self.connection_factory = connection_factory or AzureSqlConnectionFactory(settings)
        self.service = service or PortfolioPersistenceService()

    def read_only_preflight(self, manifest: Sequence[PersistenceItem]) -> PortfolioPersistencePlan:
        with self.connection_factory.connect() as connection:
            try:
                return self.service.plan(SqlPortfolioPersistenceStore(connection.cursor()), manifest, lock=False)
            finally:
                connection.rollback()

    def persist(self, manifest: Sequence[PersistenceItem]) -> PortfolioPersistenceSummary:
        if not self.settings.allow_azure_sql_writes:
            raise PermissionError("Azure SQL writes are disabled; persistence requires the explicit CLI flag and ALLOW_AZURE_SQL_WRITES=true")
        with self.connection_factory.connect() as connection:
            try:
                store = SqlPortfolioPersistenceStore(connection.cursor())
                plan = self.service.plan(store, manifest, lock=True)
                summary = self.service.persist(store, manifest, expected_plan=plan)
                connection.commit()
                return summary
            except Exception:
                connection.rollback()
                raise


def _run_key(metadata: dict[str, Any], content_sha: bytes) -> str:
    return _natural("run", metadata["dataset_key"], metadata["timeframe_start"], metadata["timeframe_end"], metadata["date_basis"], metadata["engine_version"], metadata.get("comparison_set_key"), content_sha)


def _natural(entity: str, *parts: Any) -> str:
    return f"v2:{entity}:{hashlib.sha256(_canonical(parts).encode('utf-8')).hexdigest()}"


def _item(entity: str, key: str, payload: dict[str, Any], *, hash_exclusions: set[str] | None = None) -> PersistenceItem:
    material = {name: value for name, value in payload.items() if name not in (hash_exclusions or set())}
    return PersistenceItem(entity, key, _sha(material), payload)


def _sha(value: Any) -> bytes:
    return hashlib.sha256(_canonical(value).encode("utf-8")).digest()


def _canonical(value: Any) -> str:
    def encode(item: Any) -> Any:
        if isinstance(item, RecordReference): return {"$ref": [item.entity_type, item.natural_key]}
        if isinstance(item, bytes): return {"$bytes": item.hex()}
        return to_jsonable_python(item)
    return json.dumps(value, default=encode, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def _required(mapping: dict[str, int], key: str, entity: str) -> int:
    if key not in mapping:
        raise KeyError(f"unresolved {entity} identity: {key}")
    return mapping[key]


def _scope_ids(scope_type: str, scope_key: str, identities: PortfolioIdentityMap) -> dict[str, int | None]:
    return {
        "brand_id": _required(identities.brand_ids, scope_key, "brand") if scope_type == "brand" else None,
        "category_id": _required(identities.category_ids, scope_key, "category") if scope_type == "category" else None,
        "product_id": _required(identities.product_ids, scope_key, "product") if scope_type == "product" else None,
        "product_sku_id": _required(identities.product_sku_ids, scope_key, "SKU") if scope_type == "product_sku" else None,
        "source_id": _required(identities.source_ids, scope_key, "source") if scope_type == "source" else None,
    }


def _resolve_payload(payload: dict[str, Any], resolved: dict[tuple[str, str], int]) -> dict[str, Any]:
    output: dict[str, Any] = {}
    for key, value in payload.items():
        if isinstance(value, RecordReference):
            reference = (value.entity_type, value.natural_key)
            if reference not in resolved:
                raise RuntimeError(f"persistence dependency has not been resolved: {reference}")
            output[key] = resolved[reference]
        elif isinstance(value, datetime) and value.tzinfo is not None:
            output[key] = value.astimezone(timezone.utc).replace(tzinfo=None)
        else:
            output[key] = value
    return output


def persistence_manifest_to_jsonable(items: Sequence[PersistenceItem]) -> list[dict[str, Any]]:
    """Serialize a manifest without losing its dependency references."""
    def encode(value: Any) -> Any:
        if isinstance(value, RecordReference):
            return {"$ref": [value.entity_type, value.natural_key]}
        if isinstance(value, bytes):
            return {"$bytes": value.hex()}
        if isinstance(value, datetime):
            return {"$datetime": value.isoformat()}
        if isinstance(value, date):
            return {"$date": value.isoformat()}
        if isinstance(value, Decimal):
            return {"$decimal": str(value)}
        if isinstance(value, dict):
            return {key: encode(item) for key, item in value.items()}
        if isinstance(value, (list, tuple)):
            return [encode(item) for item in value]
        return to_jsonable_python(value)

    return [{
        "entity_type": item.entity_type,
        "natural_key": item.natural_key,
        "material_sha256": item.material_sha256.hex(),
        "payload": encode(item.payload),
    } for item in items]


def persistence_manifest_from_jsonable(rows: Sequence[dict[str, Any]]) -> tuple[PersistenceItem, ...]:
    """Restore a serialized manifest, including internal record references."""
    def decode(value: Any) -> Any:
        if isinstance(value, dict) and set(value) == {"$ref"}:
            reference = value["$ref"]
            if not isinstance(reference, list) or len(reference) != 2:
                raise ValueError("invalid persistence record reference")
            return RecordReference(str(reference[0]), str(reference[1]))
        if isinstance(value, dict) and set(value) == {"$bytes"}:
            return bytes.fromhex(str(value["$bytes"]))
        if isinstance(value, dict) and set(value) == {"$datetime"}:
            return datetime.fromisoformat(str(value["$datetime"]))
        if isinstance(value, dict) and set(value) == {"$date"}:
            return date.fromisoformat(str(value["$date"]))
        if isinstance(value, dict) and set(value) == {"$decimal"}:
            return Decimal(str(value["$decimal"]))
        if isinstance(value, dict):
            return {key: decode(item) for key, item in value.items()}
        if isinstance(value, list):
            return [decode(item) for item in value]
        return value

    items = tuple(PersistenceItem(
        entity_type=str(row["entity_type"]),
        natural_key=str(row["natural_key"]),
        material_sha256=bytes.fromhex(str(row["material_sha256"])),
        payload=decode(row["payload"]),
    ) for row in rows)
    _validate_manifest(items)
    return items


def _validate_manifest(items: Sequence[PersistenceItem]) -> None:
    seen: dict[tuple[str, str], bytes] = {}
    for item in items:
        if item.entity_type not in TABLE_SPECS:
            raise ValueError(f"unsupported persistence entity: {item.entity_type}")
        key = (item.entity_type, item.natural_key)
        if key in seen:
            if seen[key] != item.material_sha256:
                raise PortfolioPersistenceConflict(f"duplicate natural key with differing payload: {key}")
            raise ValueError(f"duplicate persistence item: {key}")
        seen[key] = item.material_sha256


def _validate_recommendation_history(
    events: Sequence[RecommendationEventInput],
    opportunity_keys: set[str],
) -> None:
    grouped: dict[str, list[RecommendationEventInput]] = {}
    for event in events:
        if event.opportunity_key not in opportunity_keys:
            raise KeyError(f"recommendation event references an opportunity outside this governed manifest: {event.opportunity_key}")
        grouped.setdefault(event.opportunity_key, []).append(event)
    for opportunity_key, history in grouped.items():
        state = "candidate"
        for event in sorted(history, key=lambda value: (value.occurred_at, value.event_key)):
            if event.from_status is not None and event.from_status != state:
                raise ValueError(f"recommendation history from_status mismatch for {opportunity_key}: expected {state}")
            if event.event_type == "submitted" and state != "candidate":
                raise ValueError("only candidate recommendations can be submitted")
            if event.event_type in {"approved", "rejected"} and state != "under_review":
                raise ValueError("recommendations must be under review before approval or rejection")
            if event.event_type == "finalized" and state != "approved":
                raise ValueError("only approved recommendations can be finalized")
            if event.event_type == "reopened" and state not in {"approved", "rejected"}:
                raise ValueError("only approved or rejected recommendations can be reopened")
            if event.event_type == "owner_assigned" and event.to_status != state:
                raise ValueError("owner assignment cannot change recommendation status")
            state = event.to_status


def _inspect_many(store: PersistenceStore, items: Sequence[PersistenceItem], *, lock: bool) -> dict[str, PersistenceInspection]:
    inspect_many = getattr(store, "inspect_many", None)
    if inspect_many is not None:
        return inspect_many(items, lock=lock)
    return {item.natural_key: store.inspect(item, lock=lock) for item in items}


def _insert_many(
    store: PersistenceStore,
    items: Sequence[PersistenceItem],
    payloads: Sequence[dict[str, Any]],
) -> dict[str, int]:
    insert_many = getattr(store, "insert_many", None)
    if insert_many is not None:
        return insert_many(items, payloads)
    return {
        item.natural_key: store.insert(item, payload)
        for item, payload in zip(items, payloads, strict=True)
    }
