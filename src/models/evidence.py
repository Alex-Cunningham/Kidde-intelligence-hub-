from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, model_validator


class RatingEvidenceType(StrEnum):
    SOURCE_OBSERVED = "source_observed"
    CALCULATED = "calculated"
    MISSING = "missing"


class ReviewSkuMappingStatus(StrEnum):
    EXACT = "exact"
    CANDIDATE = "candidate"
    POOLED_VARIANT_AMBIGUOUS = "pooled_variant_ambiguous"
    REJECTED_CROSS_VARIANT = "rejected_cross_variant"


class MetricScopeType(StrEnum):
    DATASET = "dataset"
    BRAND = "brand"
    CATEGORY = "category"
    PRODUCT = "product"
    PRODUCT_SKU = "product_sku"
    LISTING = "listing"
    SOURCE = "source"
    TAXONOMY_TERM = "taxonomy_term"
    CUSTOM = "custom"


class CollectionAttemptStatus(StrEnum):
    STARTED = "started"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    BLOCKED = "blocked"
    SKIPPED = "skipped"


class RetryState(StrEnum):
    NOT_APPLICABLE = "not_applicable"
    PENDING = "pending"
    SCHEDULED = "scheduled"
    EXHAUSTED = "exhausted"
    RESOLVED = "resolved"


class SignalEvidenceType(StrEnum):
    REVIEW = "review"
    CALCULATED_METRIC = "calculated_metric"
    PRICE_OBSERVATION = "price_observation"
    RATING_REVIEW_OBSERVATION = "rating_review_observation"
    PRODUCT_SPECIFICATION = "product_specification"


class ReviewRatingEvidence(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    review_id: int = Field(gt=0)
    rating_evidence_type: RatingEvidenceType
    rating_evidence_notes: str | None = Field(default=None, max_length=1000)


class ReviewSkuMapping(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    review_id: int = Field(gt=0)
    product_sku_id: int | None = Field(default=None, gt=0)
    mapping_status: ReviewSkuMappingStatus
    confidence_score: Decimal | None = Field(default=None, ge=0, le=1)
    mapping_rationale: str | None = Field(default=None, max_length=2000)
    mapped_by: str | None = Field(default=None, max_length=200)
    reviewed_by: str | None = Field(default=None, max_length=200)
    reviewed_at: datetime | None = None

    @model_validator(mode="after")
    def validate_mapping_target(self) -> "ReviewSkuMapping":
        if (
            self.mapping_status != ReviewSkuMappingStatus.POOLED_VARIANT_AMBIGUOUS
            and self.product_sku_id is None
        ):
            raise ValueError("exact, candidate, and rejected mappings require product_sku_id")
        if self.reviewed_at is not None and not self.reviewed_by:
            raise ValueError("reviewed_by is required when reviewed_at is present")
        return self


class CalculatedMetric(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    calculation_key: str = Field(min_length=1, max_length=500)
    metric_code: str = Field(min_length=1, max_length=150, pattern=r"^[A-Za-z0-9_.-]+$")
    metric_name: str = Field(min_length=1, max_length=300)
    scope_type: MetricScopeType
    brand_id: int | None = Field(default=None, gt=0)
    category_id: int | None = Field(default=None, gt=0)
    product_id: int | None = Field(default=None, gt=0)
    product_sku_id: int | None = Field(default=None, gt=0)
    listing_id: int | None = Field(default=None, gt=0)
    source_id: int | None = Field(default=None, gt=0)
    taxonomy_term_id: int | None = Field(default=None, gt=0)
    scope_reference: str | None = Field(default=None, max_length=500)
    numeric_value: Decimal | None = None
    text_value: str | None = Field(default=None, max_length=2000)
    metric_unit: str | None = Field(default=None, max_length=100)
    numerator: Decimal | None = Field(default=None, ge=0)
    denominator: Decimal | None = Field(default=None, ge=0)
    sample_size: int | None = Field(default=None, ge=0)
    calculation_method: str = Field(min_length=1, max_length=200)
    calculation_version: str = Field(min_length=1, max_length=100)
    measurement_period_start: date | None = None
    measurement_period_end: date | None = None
    calculated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    calculation_metadata: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def validate_metric(self) -> "CalculatedMetric":
        if (self.numeric_value is None) == (self.text_value is None):
            raise ValueError("exactly one of numeric_value or text_value is required")
        scope_fields = {
            MetricScopeType.BRAND: self.brand_id,
            MetricScopeType.CATEGORY: self.category_id,
            MetricScopeType.PRODUCT: self.product_id,
            MetricScopeType.PRODUCT_SKU: self.product_sku_id,
            MetricScopeType.LISTING: self.listing_id,
            MetricScopeType.SOURCE: self.source_id,
            MetricScopeType.TAXONOMY_TERM: self.taxonomy_term_id,
        }
        if self.scope_type in scope_fields and scope_fields[self.scope_type] is None:
            raise ValueError(f"{self.scope_type.value} scope requires its matching entity ID")
        if self.scope_type in {MetricScopeType.DATASET, MetricScopeType.CUSTOM} and not self.scope_reference:
            raise ValueError(f"{self.scope_type.value} scope requires scope_reference")
        if (
            self.measurement_period_start is not None
            and self.measurement_period_end is not None
            and self.measurement_period_end < self.measurement_period_start
        ):
            raise ValueError("measurement_period_end cannot precede measurement_period_start")
        return self


class CollectionAttempt(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    collection_run_id: int | None = Field(default=None, gt=0)
    source_id: int = Field(gt=0)
    entity_type: str = Field(min_length=1, max_length=100)
    entity_reference: str = Field(min_length=1, max_length=500)
    request_url: str | None = Field(default=None, max_length=2048)
    collection_stage: str = Field(min_length=1, max_length=100)
    attempt_status: CollectionAttemptStatus
    http_status_code: int | None = Field(default=None, ge=100, le=599)
    result_classification: str | None = Field(default=None, max_length=100)
    error_category: str | None = Field(default=None, max_length=100)
    is_retryable: bool = False
    sanitized_error_message: str | None = Field(default=None, max_length=1000)
    retry_state: RetryState = RetryState.NOT_APPLICABLE
    retry_count: int = Field(default=0, ge=0)
    next_retry_at: datetime | None = None
    attempted_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    completed_at: datetime | None = None
    resolved_at: datetime | None = None
    resolution_notes: str | None = Field(default=None, max_length=2000)

    @model_validator(mode="after")
    def validate_attempt(self) -> "CollectionAttempt":
        if self.next_retry_at is not None and not self.is_retryable:
            raise ValueError("next_retry_at requires is_retryable=true")
        if self.attempt_status in {
            CollectionAttemptStatus.FAILED,
            CollectionAttemptStatus.BLOCKED,
        } and not (self.error_category or self.result_classification):
            raise ValueError("failed or blocked attempts require an error/result classification")
        if self.completed_at is not None and self.completed_at < self.attempted_at:
            raise ValueError("completed_at cannot precede attempted_at")
        if self.resolved_at is not None and self.resolved_at < self.attempted_at:
            raise ValueError("resolved_at cannot precede attempted_at")
        return self


class SignalEvidenceLink(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    intelligence_signal_id: int = Field(gt=0)
    evidence_type: SignalEvidenceType
    review_id: int | None = Field(default=None, gt=0)
    calculated_metric_id: int | None = Field(default=None, gt=0)
    price_observation_id: int | None = Field(default=None, gt=0)
    rating_review_observation_id: int | None = Field(default=None, gt=0)
    product_specification_id: int | None = Field(default=None, gt=0)
    evidence_note: str | None = Field(default=None, max_length=1000)
    relevance_score: Decimal | None = Field(default=None, ge=0, le=1)

    @model_validator(mode="after")
    def validate_evidence_target(self) -> "SignalEvidenceLink":
        targets = {
            SignalEvidenceType.REVIEW: self.review_id,
            SignalEvidenceType.CALCULATED_METRIC: self.calculated_metric_id,
            SignalEvidenceType.PRICE_OBSERVATION: self.price_observation_id,
            SignalEvidenceType.RATING_REVIEW_OBSERVATION: self.rating_review_observation_id,
            SignalEvidenceType.PRODUCT_SPECIFICATION: self.product_specification_id,
        }
        populated = [value for value in targets.values() if value is not None]
        if len(populated) != 1 or targets[self.evidence_type] is None:
            raise ValueError("exactly one evidence ID matching evidence_type is required")
        return self


class DeterministicReviewAnalysis(BaseModel):
    """A governed rule result ready for dbo.review_analyses persistence."""

    model_config = ConfigDict(str_strip_whitespace=True)

    review_id: int = Field(gt=0)
    overall_sentiment: str = Field(pattern=r"^(positive|neutral|negative|unknown)$")
    rating_used: Decimal | None = Field(default=None, ge=0, le=5)
    rating_evidence_type: RatingEvidenceType
    provider_identifier: str = Field(default="deterministic-rule-engine", max_length=100)
    model_identifier: str = Field(default="rating-threshold-v1", max_length=200)
    analysis_version: str = Field(min_length=1, max_length=100)
    analyzed_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    analysis_metadata: dict[str, Any] = Field(default_factory=dict)


class DeterministicThemeAssignment(BaseModel):
    """A versioned rule assignment ready for dbo.review_term_assignments."""

    model_config = ConfigDict(str_strip_whitespace=True)

    review_id: int = Field(gt=0)
    review_analysis_id: int = Field(gt=0)
    taxonomy_term_id: int = Field(gt=0)
    theme_sentiment: str = Field(pattern=r"^(positive|neutral|negative|unknown)$")
    classified_by: str = Field(default="governed-regex-v1", max_length=200)
    classified_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class DeterministicIntelligenceSignal(BaseModel):
    """An evidence-gated signal; it deliberately contains no recommendation."""

    model_config = ConfigDict(str_strip_whitespace=True)

    signal_key: str = Field(min_length=1, max_length=500)
    signal_type: str = Field(
        pattern=r"^(strength|friction|watch|competitive|customer_value|insufficient_evidence)$"
    )
    signal_title: str = Field(min_length=1, max_length=500)
    signal_description: str | None = None
    brand_id: int | None = Field(default=None, gt=0)
    product_id: int | None = Field(default=None, gt=0)
    listing_id: int | None = Field(default=None, gt=0)
    taxonomy_term_id: int | None = Field(default=None, gt=0)
    generator_identifier: str = Field(default="backend-v1-deterministic-analysis", max_length=200)
    generation_version: str = Field(min_length=1, max_length=100)
    generated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    supporting_metadata: dict[str, Any] = Field(default_factory=dict)
