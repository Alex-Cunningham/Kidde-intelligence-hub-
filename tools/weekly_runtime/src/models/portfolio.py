from __future__ import annotations

import hashlib
import json
from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, HttpUrl, computed_field, field_validator, model_validator

from src.models.evidence import RatingEvidenceType, ReviewSkuMappingStatus
from src.models.reviews import CollectedReview
from src.processing.normalization import normalize_identifier
from src.processing.source_registry import SourceRegistry, default_source_registry


class IdentifierType(StrEnum):
    MANUFACTURER_MODEL = "manufacturer_model"
    MPN = "mpn"
    GTIN = "gtin"
    UPC = "upc"
    RETAILER_ITEM_ID = "retailer_item_id"
    SOURCE_MODEL_ALIAS = "source_model_alias"
    INTERNAL_SKU = "internal_sku"
    BUNDLE_CODE = "bundle_code"


SOURCE_SCOPED_IDENTIFIER_TYPES = {
    IdentifierType.RETAILER_ITEM_ID,
    IdentifierType.SOURCE_MODEL_ALIAS,
}


class SkuIdentifierContract(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    identifier_type: IdentifierType
    value: str = Field(min_length=1, max_length=500)
    source_name: str | None = Field(default=None, max_length=300)
    market_code: str = Field(default="GLOBAL", min_length=2, max_length=20)
    is_primary: bool = False
    mapping_status: str = "confirmed"
    confidence_score: Decimal | None = Field(default=None, ge=0, le=1)
    provenance_url: HttpUrl | None = None

    @field_validator("market_code")
    @classmethod
    def normalize_market(cls, value: str) -> str:
        return value.upper()

    @model_validator(mode="after")
    def validate_scope(self) -> "SkuIdentifierContract":
        if self.identifier_type in SOURCE_SCOPED_IDENTIFIER_TYPES and not self.source_name:
            raise ValueError(f"{self.identifier_type.value} requires source_name")
        if self.mapping_status not in {"candidate", "confirmed", "rejected", "needs_review"}:
            raise ValueError("unsupported identifier mapping_status")
        return self

    @computed_field
    @property
    def normalized_value(self) -> str:
        return normalize_identifier(self.value) or self.value.strip().upper()

    @property
    def lookup_key(self) -> tuple[str, str, str, str]:
        source = (self.source_name or "").casefold() if self.identifier_type in SOURCE_SCOPED_IDENTIFIER_TYPES else ""
        return (self.identifier_type.value, self.normalized_value, source, self.market_code)


class ManifestCoverageStatus(StrEnum):
    EXPECTED = "expected"
    OUT_OF_SCOPE = "out_of_scope"
    EXCEPTED = "excepted"


class ManifestObservedStatus(StrEnum):
    OBSERVED = "observed"
    NOT_OBSERVED = "not_observed"
    NOT_APPLICABLE = "not_applicable"


class CatalogManifestItemContract(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    expected_identity_key: str | None = Field(default=None, max_length=500)
    product_name: str | None = Field(default=None, max_length=500)
    identifiers: list[SkuIdentifierContract] = Field(min_length=1)
    lifecycle_status: str = "unknown"
    coverage_status: ManifestCoverageStatus = ManifestCoverageStatus.EXPECTED
    observed_status: ManifestObservedStatus = ManifestObservedStatus.NOT_OBSERVED
    exception_reason: str | None = Field(default=None, max_length=2000)
    metadata: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def validate_item(self) -> "CatalogManifestItemContract":
        if self.coverage_status == ManifestCoverageStatus.EXCEPTED and not self.exception_reason:
            raise ValueError("excepted manifest items require exception_reason")
        if self.lifecycle_status not in {"current", "legacy", "discontinued", "upcoming", "unknown"}:
            raise ValueError("unsupported lifecycle_status")
        keys = [identifier.lookup_key for identifier in self.identifiers]
        if len(keys) != len(set(keys)):
            raise ValueError("manifest item contains duplicate identifier aliases")
        return self

    @computed_field
    @property
    def identity_key(self) -> str:
        if self.expected_identity_key:
            return self.expected_identity_key
        material = "|".join(":".join(key) for key in sorted(identifier.lookup_key for identifier in self.identifiers))
        return hashlib.sha256(material.encode("utf-8")).hexdigest()


class CatalogManifestContract(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    schema_version: str = "2.0.0"
    manifest_key: str = Field(min_length=1, max_length=300)
    manifest_name: str = Field(min_length=1, max_length=500)
    brand_name: str = Field(min_length=1, max_length=200)
    source_name: str = Field(min_length=1, max_length=300)
    market_code: str = Field(default="GLOBAL", min_length=2, max_length=20)
    generated_at: datetime
    effective_at: datetime | None = None
    manifest_status: str = "draft"
    source_reference: str | None = Field(default=None, max_length=2048)
    items: list[CatalogManifestItemContract]
    metadata: dict[str, Any] = Field(default_factory=dict)

    @field_validator("market_code")
    @classmethod
    def normalize_market(cls, value: str) -> str:
        return value.upper()

    @model_validator(mode="after")
    def validate_manifest(self) -> "CatalogManifestContract":
        if self.schema_version != "2.0.0":
            raise ValueError("unsupported catalog manifest schema_version")
        if self.manifest_status not in {"draft", "approved", "superseded", "archived"}:
            raise ValueError("unsupported manifest_status")
        keys = [item.identity_key for item in self.items]
        if len(keys) != len(set(keys)):
            raise ValueError("catalog manifest contains duplicate expected_identity_key values")
        return self

    @computed_field
    @property
    def content_sha256(self) -> str:
        payload = self.model_dump(mode="json", exclude_computed_fields=True)
        return hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()


class ObservedSkuContract(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    observed_key: str = Field(min_length=1, max_length=500)
    brand_name: str = Field(min_length=1, max_length=200)
    source_name: str = Field(min_length=1, max_length=300)
    market_code: str = Field(default="GLOBAL", min_length=2, max_length=20)
    product_sku_id: int | None = Field(default=None, gt=0)
    listing_id: int | None = Field(default=None, gt=0)
    identifiers: list[SkuIdentifierContract] = Field(min_length=1)

    @field_validator("market_code")
    @classmethod
    def normalize_market(cls, value: str) -> str:
        return value.upper()


class EvidenceDatasetContract(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    dataset_key: str = Field(min_length=1, max_length=300)
    dataset_name: str = Field(min_length=1, max_length=500)
    dataset_type: str
    dataset_status: str = "draft"
    description: str | None = Field(default=None, max_length=2000)
    measurement_period_start: date | None = None
    measurement_period_end: date | None = None
    provenance: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def validate_dataset(self) -> "EvidenceDatasetContract":
        if self.dataset_type not in {"review_batch", "comparison_panel", "catalog_snapshot", "analysis_population", "custom"}:
            raise ValueError("unsupported dataset_type")
        if self.dataset_status not in {"draft", "approved", "superseded", "archived"}:
            raise ValueError("unsupported dataset_status")
        if self.measurement_period_start and self.measurement_period_end and self.measurement_period_end < self.measurement_period_start:
            raise ValueError("measurement period end precedes start")
        return self


class GovernedReviewItemContract(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    review_key: str = Field(min_length=1, max_length=500)
    brand_name: str = Field(min_length=1, max_length=200)
    product_name: str = Field(min_length=1, max_length=500)
    category_name: str | None = Field(default=None, max_length=200)
    listing_url: HttpUrl
    review_url: HttpUrl | None = None
    external_review_id: str | None = Field(default=None, max_length=500)
    sku_identifiers: list[SkuIdentifierContract] = Field(min_length=1)
    canonical_product_sku_id: int | None = Field(default=None, gt=0)
    mapping_status: ReviewSkuMappingStatus = ReviewSkuMappingStatus.CANDIDATE
    mapping_confidence: Decimal | None = Field(default=None, ge=0, le=1)
    reviewer_display_name: str | None = Field(default=None, max_length=500)
    title: str | None = Field(default=None, max_length=1000)
    body: str | None = None
    rating: Decimal | None = Field(default=None, ge=0)
    rating_scale: Decimal = Field(default=Decimal("5"), gt=0)
    rating_evidence_type: RatingEvidenceType = RatingEvidenceType.SOURCE_OBSERVED
    rating_evidence_notes: str | None = Field(default=None, max_length=1000)
    review_date: date | None = None
    collected_at: datetime | None = None
    is_incentivized: bool | None = None
    is_verified_purchase: bool | None = None
    helpful_vote_count: int | None = Field(default=None, ge=0)
    raw_evidence_reference: str | None = Field(default=None, max_length=2048)
    raw_evidence: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def validate_review(self) -> "GovernedReviewItemContract":
        if self.rating is None and self.rating_evidence_type != RatingEvidenceType.MISSING:
            raise ValueError("missing rating requires rating_evidence_type=missing")
        if self.rating is not None and self.rating > self.rating_scale:
            raise ValueError("rating cannot exceed rating_scale")
        if self.mapping_status == ReviewSkuMappingStatus.EXACT and not self.canonical_product_sku_id:
            raise ValueError("exact mapping requires canonical_product_sku_id")
        if not self.title and not self.body and self.rating is None:
            raise ValueError("review requires text or a rating")
        return self

    @property
    def model_sku_reference(self) -> str:
        primary = sorted(self.sku_identifiers, key=lambda item: (not item.is_primary, item.identifier_type.value))[0]
        return primary.value


class GovernedReviewBatchContract(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    schema_version: str = "2.0.0"
    batch_key: str = Field(min_length=1, max_length=300)
    batch_name: str = Field(min_length=1, max_length=500)
    source_name: str = Field(min_length=1, max_length=300)
    market_code: str = Field(default="GLOBAL", min_length=2, max_length=20)
    collection_method: str
    collected_at: datetime
    dataset: EvidenceDatasetContract | None = None
    provenance_url: str | None = Field(default=None, max_length=2048)
    reviews: list[GovernedReviewItemContract]
    metadata: dict[str, Any] = Field(default_factory=dict)

    @field_validator("market_code")
    @classmethod
    def normalize_market(cls, value: str) -> str:
        return value.upper()

    @model_validator(mode="after")
    def validate_batch(self) -> "GovernedReviewBatchContract":
        if self.schema_version != "2.0.0":
            raise ValueError("unsupported review batch schema_version")
        if self.collection_method not in {"api", "http", "browser", "human_assisted", "legacy_import"}:
            raise ValueError("unsupported collection_method")
        keys = [review.review_key for review in self.reviews]
        if len(keys) != len(set(keys)):
            raise ValueError("review batch contains duplicate review_key values")
        return self

    @computed_field
    @property
    def content_sha256(self) -> str:
        payload = self.model_dump(mode="json", exclude_computed_fields=True)
        return hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()

    def to_collected_reviews(self, registry: SourceRegistry | None = None) -> list[CollectedReview]:
        source_registry = registry or default_source_registry()
        canonical_source = source_registry.canonical_name(self.source_name)
        batch_content_sha256 = self.content_sha256
        output: list[CollectedReview] = []
        for item in self.reviews:
            raw_metadata = {
                "review_batch_key": self.batch_key,
                "dataset_key": self.dataset.dataset_key if self.dataset else None,
                "batch_review_key": item.review_key,
                "mapping_status": item.mapping_status.value,
                "mapping_confidence": str(item.mapping_confidence) if item.mapping_confidence is not None else None,
                "canonical_product_sku_id": item.canonical_product_sku_id,
                "sku_identifiers": [identifier.model_dump(mode="json") for identifier in item.sku_identifiers],
                "raw_evidence_reference": item.raw_evidence_reference,
                "raw_evidence": item.raw_evidence,
                "batch_content_sha256": batch_content_sha256,
            }
            output.append(
                CollectedReview.model_validate(
                    {
                        "source_name": self.source_name,
                        "canonical_source_name": canonical_source,
                        "brand_name": item.brand_name,
                        "category_name": item.category_name,
                        "product_name": item.product_name,
                        "model_sku": item.model_sku_reference,
                        "listing_url": str(item.listing_url),
                        "external_review_id": item.external_review_id,
                        "review_url": str(item.review_url or item.listing_url),
                        "reviewer_display_name": item.reviewer_display_name,
                        "review_title": item.title,
                        "review_text": item.body,
                        "star_rating": item.rating,
                        "rating_scale": item.rating_scale,
                        "rating_evidence_type": item.rating_evidence_type,
                        "rating_evidence_notes": item.rating_evidence_notes,
                        "review_date": item.review_date,
                        "collected_at": item.collected_at or self.collected_at,
                        "is_incentivized": item.is_incentivized,
                        "is_verified_purchase": item.is_verified_purchase,
                        "helpful_vote_count": item.helpful_vote_count,
                        "raw_metadata": raw_metadata,
                    }
                )
            )
        return output


class ComparisonSetMemberContract(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    product_sku_id: int = Field(gt=0)
    member_role: str = "peer"
    display_order: int | None = Field(default=None, ge=0)
    competitive_product_mapping_id: int | None = Field(default=None, gt=0)
    rationale: str | None = Field(default=None, max_length=2000)
    governance_status: str = "candidate"

    @model_validator(mode="after")
    def validate_member(self) -> "ComparisonSetMemberContract":
        if self.member_role not in {"anchor", "comparator", "peer"}:
            raise ValueError("unsupported comparison member_role")
        if self.governance_status not in {"candidate", "approved", "rejected"}:
            raise ValueError("unsupported member governance_status")
        return self


class ComparisonSetContract(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    comparison_set_key: str = Field(min_length=1, max_length=300)
    comparison_set_name: str = Field(min_length=1, max_length=500)
    comparison_purpose: str = "recommended_comparables"
    market_code: str = Field(default="GLOBAL", min_length=2, max_length=20)
    governance_status: str = "draft"
    description: str | None = Field(default=None, max_length=2000)
    members: list[ComparisonSetMemberContract] = Field(min_length=2)

    @model_validator(mode="after")
    def validate_set(self) -> "ComparisonSetContract":
        if self.comparison_purpose not in {"recommended_comparables", "assortment", "analysis_panel", "custom"}:
            raise ValueError("unsupported comparison_purpose")
        ids = [member.product_sku_id for member in self.members]
        if len(ids) != len(set(ids)):
            raise ValueError("comparison set contains duplicate canonical SKUs")
        return self
