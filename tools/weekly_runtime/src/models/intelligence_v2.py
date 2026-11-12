from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, model_validator

from src.models.evidence import RatingEvidenceType


class AnalysisDateBasis(StrEnum):
    REVIEW_DATE = "review_date"
    COLLECTED_DATE = "collected_date"
    OBSERVATION_DATE = "observation_date"


class IntelligenceSentiment(StrEnum):
    POSITIVE = "positive"
    NEUTRAL = "neutral"
    NEGATIVE = "negative"
    MIXED = "mixed"
    UNKNOWN = "unknown"


class EvidenceSufficiency(StrEnum):
    ELIGIBLE = "eligible"
    DIRECTIONAL = "directional"
    INSUFFICIENT = "insufficient"


class PortfolioReviewEvidence(BaseModel):
    """Canonical, governed review evidence supplied to the V2 engine."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, frozen=True)

    review_id: str = Field(min_length=1, max_length=500)
    dataset_key: str = Field(min_length=1, max_length=300)
    brand_key: str = Field(min_length=1, max_length=300)
    category_key: str = Field(min_length=1, max_length=300)
    product_key: str = Field(min_length=1, max_length=500)
    sku_key: str = Field(min_length=1, max_length=500)
    source_key: str = Field(min_length=1, max_length=300)
    listing_key: str | None = Field(default=None, max_length=500)
    review_date: date | None = None
    collected_at: datetime
    observation_date: date | None = None
    title: str | None = Field(default=None, max_length=1000)
    body: str | None = None
    rating: Decimal | None = Field(default=None, ge=0)
    rating_scale: Decimal = Field(default=Decimal("5"), gt=0)
    rating_evidence_type: RatingEvidenceType = RatingEvidenceType.SOURCE_OBSERVED
    raw_evidence_reference: str | None = Field(default=None, max_length=2048)
    metadata: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def validate_review(self) -> "PortfolioReviewEvidence":
        if self.rating is None and self.rating_evidence_type != RatingEvidenceType.MISSING:
            raise ValueError("missing rating requires rating_evidence_type=missing")
        if self.rating is not None and self.rating > self.rating_scale:
            raise ValueError("rating cannot exceed rating_scale")
        if not self.title and not self.body and self.rating is None:
            raise ValueError("review requires text or rating evidence")
        return self


class IntelligenceAnalysisRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, frozen=True)

    dataset_key: str = Field(min_length=1, max_length=300)
    timeframe_start: date | None = None
    timeframe_end: date | None = None
    date_basis: AnalysisDateBasis = AnalysisDateBasis.REVIEW_DATE
    comparison_set_key: str | None = Field(default=None, max_length=300)

    @model_validator(mode="after")
    def validate_timeframe(self) -> "IntelligenceAnalysisRequest":
        if self.timeframe_start and self.timeframe_end and self.timeframe_end < self.timeframe_start:
            raise ValueError("timeframe_end cannot precede timeframe_start")
        return self


class SentimentMethodContract(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, frozen=True)

    method_key: str
    method_type: str
    version: str
    provider: str | None = None
    model_identifier: str | None = None
    external_call_required: bool = False


class ReviewSentimentResult(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, frozen=True)

    review_id: str
    normalized_rating_5: Decimal | None = Field(default=None, ge=0, le=5)
    rating_sentiment: IntelligenceSentiment
    text_sentiment: IntelligenceSentiment
    effective_sentiment: IntelligenceSentiment
    method_key: str
    method_version: str
    confidence_score: Decimal = Field(ge=0, le=1)
    positive_evidence: tuple[str, ...] = ()
    negative_evidence: tuple[str, ...] = ()
    ambiguity_reasons: tuple[str, ...] = ()
    prior_effective_sentiment: IntelligenceSentiment | None = None
    label_changed: bool = False
    evidence_review_ids: tuple[str, ...]


class CustomerLanguageResult(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, frozen=True)

    phrase: str
    normalized_phrase: str
    occurrence_count: int = Field(ge=1)
    review_count: int = Field(ge=1)
    denominator: int = Field(ge=1)
    percentage: Decimal = Field(ge=0, le=100)
    sample_size: int = Field(ge=1)
    evidence_sufficiency: EvidenceSufficiency
    review_ids: tuple[str, ...]
    sentiment: IntelligenceSentiment
    theme_code: str | None = None
    sku_key: str
    brand_key: str
    source_key: str
    period_start: date | None = None
    period_end: date | None = None
    extraction_method: str
    extraction_version: str
    display_safety_status: str
    review_status: str


class RankingThresholds(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    minimum_reviews: int = Field(default=5, ge=1)
    minimum_sources: int = Field(default=2, ge=1)
    minimum_rated_reviews: int = Field(default=3, ge=1)


class ProductPerformanceRanking(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, frozen=True)

    product_key: str
    sku_keys: tuple[str, ...]
    metric_code: str
    metric_value: Decimal | None = None
    rank: int | None = Field(default=None, ge=1)
    bottom_rank: int | None = Field(default=None, ge=1)
    sample_size: int = Field(ge=0)
    rated_review_count: int = Field(ge=0)
    source_count: int = Field(ge=0)
    timeframe_start: date | None = None
    timeframe_end: date | None = None
    eligibility: EvidenceSufficiency
    reason_ineligible: str | None = None
    method_version: str


class GovernedSignal(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, frozen=True)

    signal_key: str
    signal_type: str
    definition: str
    scope_type: str
    scope_key: str
    timeframe_start: date | None = None
    timeframe_end: date | None = None
    calculation_method: str
    evidence_sufficiency: EvidenceSufficiency
    direction: str
    magnitude: Decimal | None = None
    magnitude_unit: str | None = None
    sample_size: int = Field(ge=0)
    denominator: Decimal | None = Field(default=None, ge=0)
    supporting_metric_keys: tuple[str, ...]
    supporting_review_ids: tuple[str, ...]
    method_version: str


class RecommendationApprovalStatus(StrEnum):
    CANDIDATE = "candidate"
    UNDER_REVIEW = "under_review"
    APPROVED = "approved"
    REJECTED = "rejected"


class OpportunityRecommendation(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, frozen=True)

    opportunity_key: str
    reporting_month: date
    opportunity: str
    rationale: str
    supporting_signal_ids: tuple[str, ...]
    supporting_evidence_ids: tuple[str, ...]
    proposed_recommendation: str | None = None
    draft_method: str | None = None
    approval_status: RecommendationApprovalStatus = RecommendationApprovalStatus.CANDIDATE
    approver: str | None = None
    final_recommendation: str | None = None
    owner: str | None = None

    @model_validator(mode="after")
    def protect_publication(self) -> "OpportunityRecommendation":
        if self.reporting_month.day != 1:
            raise ValueError("reporting_month must be the first day of the month")
        if self.final_recommendation and self.approval_status != RecommendationApprovalStatus.APPROVED:
            raise ValueError("final recommendation requires approved status")
        if self.approval_status == RecommendationApprovalStatus.APPROVED and not self.approver:
            raise ValueError("approved recommendation requires approver")
        return self
