from __future__ import annotations

import hashlib
import json
import re
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, HttpUrl, computed_field, field_validator, model_validator

from src.collectors.adapter_contract import (
    AdapterCapabilities,
    CollectionMethod,
    DiscoveryPage,
    RawEvidenceFixture,
    SourceAdapter,
    SourceAdapterConfig,
)
from src.models.evidence import ReviewSkuMappingStatus
from src.models.portfolio import IdentifierType, SkuIdentifierContract
from src.models.products import AvailabilityStatus, CollectedProduct


LOWES_SOURCE_NAME = "Lowe's"
LOWES_REVIEW_NAMESPACE = "Lowe's"
LOWES_SYNTHETIC_NAMESPACE = "lowes_us:synthetic:v1"


class LowesReviewAdapterError(RuntimeError):
    pass


class LowesEvidenceConflict(LowesReviewAdapterError):
    pass


def normalize_lowes_identifier(value: object) -> str:
    return re.sub(r"[^A-Z0-9]", "", str(value or "").upper())


def lowes_synthetic_identity_hash(
    destination_item_id: str, review: "LowesReviewObservation"
) -> str:
    """Deterministic source-wide fallback when Lowe's exposes no native ID.

    ``destination_item_id`` remains in the signature for backward compatibility,
    but is deliberately not identity material. Lowe's pools the same review across
    multiple destination listings; destination observations are retained as
    lineage and must not create duplicate review facts.
    """

    del destination_item_id

    def stable(value: object) -> str | None:
        if value is None:
            return None
        cleaned = " ".join(str(value).split()).casefold()
        return cleaned or None

    material = {
        "namespace": LOWES_SYNTHETIC_NAMESPACE,
        "reviewer_display_name": stable(review.reviewer_display_name),
        "review_date": review.review_date.isoformat() if review.review_date else None,
        "rating": str(review.rating.normalize()) if review.rating is not None else None,
        "title": stable(review.title),
        "body": stable(review.body),
        "reviewed_product_name": stable(review.reviewed_product_name),
        "reviewed_lowes_product_id": stable(review.reviewed_lowes_product_id),
        "reviewed_lowes_item_id": stable(review.reviewed_lowes_item_id),
        "reviewed_model": stable(review.reviewed_model),
        "reviewed_pack_quantity": review.reviewed_pack_quantity,
        "origin_source": stable(review.origin_source),
        "origin_review_id": stable(review.origin_review_id),
    }
    return hashlib.sha256(_canonical_json_bytes(material)).hexdigest()


class LowesReviewTarget(BaseModel):
    """One locked Lowe's listing with an exact governed canonical SKU."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    lowes_product_id: str = Field(pattern=r"^[0-9]+$", max_length=30)
    lowes_item_id: str = Field(pattern=r"^[0-9]+$", max_length=30)
    product_url: HttpUrl
    brand_name: str = Field(min_length=1, max_length=200)
    product_name: str = Field(min_length=1, max_length=500)
    category_name: str = Field(min_length=1, max_length=200)
    manufacturer_identifiers: list[SkuIdentifierContract] = Field(min_length=1)
    canonical_product_sku_id: int = Field(gt=0)
    mapping_status: ReviewSkuMappingStatus = ReviewSkuMappingStatus.EXACT
    pack_quantity: int = Field(default=1, ge=1)
    governance_notes: str = Field(min_length=1, max_length=2000)

    @model_validator(mode="after")
    def validate_exact_identity(self) -> "LowesReviewTarget":
        if self.brand_name != "First Alert":
            raise ValueError("Lowe's Wave 1 is locked to First Alert")
        if self.mapping_status != ReviewSkuMappingStatus.EXACT:
            raise ValueError("Lowe's production targets must be exact")
        if self.pack_quantity != 1:
            raise ValueError("Lowe's Wave 1 only permits governed single-unit listings")
        if str(self.product_url).rstrip("/").split("/")[-1] != self.lowes_product_id:
            raise ValueError("Lowe's product URL must end with the governed product ID")
        if not any(
            item.identifier_type in {IdentifierType.MANUFACTURER_MODEL, IdentifierType.MPN}
            and item.mapping_status == "confirmed"
            for item in self.manufacturer_identifiers
        ):
            raise ValueError("exact Lowe's target requires a confirmed model or MPN")
        return self


class LowesListingObservation(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, frozen=True)

    lowes_product_id: str
    lowes_item_id: str
    canonical_url: HttpUrl
    title: str
    brand_name: str
    model_number: str | None = None
    manufacturer_part_number: str | None = None
    pack_quantity: int | None = Field(default=None, ge=1)
    seller: str | None = None
    price: Decimal | None = Field(default=None, ge=0)
    currency_code: str = "USD"
    availability: AvailabilityStatus = AvailabilityStatus.UNKNOWN
    aggregate_rating: Decimal | None = Field(default=None, ge=0, le=5)
    aggregate_review_count: int | None = Field(default=None, ge=0)
    observed_at: datetime


class LowesManufacturerResponse(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, frozen=True)

    response_id: str | None = Field(default=None, max_length=500)
    author: str | None = Field(default=None, max_length=500)
    body: str | None = None
    response_date: date | None = None

    @field_validator("response_date", mode="before")
    @classmethod
    def parse_source_date(cls, value: object) -> object:
        return _source_date(value)


class LowesReviewObservation(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, frozen=True)

    native_review_id: str | None = Field(default=None, max_length=500)
    review_date: date | None = None
    title: str | None = Field(default=None, max_length=1000)
    body: str | None = None
    rating: Decimal | None = Field(default=None, ge=0, le=5)
    reviewer_display_name: str | None = Field(default=None, max_length=500)
    verified_purchase: bool | None = None
    incentivized: bool | None = None
    reviewer_program: str | None = Field(default=None, max_length=500)
    recommended: bool | None = None
    manufacturer_response: LowesManufacturerResponse | None = None
    syndication_status: bool | None = None
    origin_source: str | None = Field(default=None, max_length=500)
    origin_review_id: str | None = Field(default=None, max_length=500)
    reviewed_product_name: str | None = Field(default=None, max_length=1000)
    reviewed_product_url: HttpUrl | None = None
    reviewed_lowes_product_id: str | None = Field(default=None, max_length=30)
    reviewed_lowes_item_id: str | None = Field(default=None, max_length=30)
    reviewed_model: str | None = Field(default=None, max_length=500)
    reviewed_pack_quantity: int | None = Field(default=None, ge=1)
    raw_metadata: dict[str, Any] = Field(default_factory=dict)

    @field_validator("review_date", mode="before")
    @classmethod
    def parse_source_date(cls, value: object) -> object:
        return _source_date(value)

    @computed_field
    @property
    def deduplication_key(self) -> tuple[str, str] | None:
        if not self.native_review_id:
            return None
        return (LOWES_REVIEW_NAMESPACE, self.native_review_id)


class LowesReviewPageObservation(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, frozen=True)

    listing: LowesListingObservation
    requested_offset: int = Field(ge=0)
    observed_offset: int = Field(ge=0)
    page_size: int = Field(ge=1, le=100)
    next_offset: int | None = Field(default=None, ge=0)
    total_results: int | None = Field(default=None, ge=0)
    reviews: tuple[LowesReviewObservation, ...]
    source_url: HttpUrl
    captured_at: datetime
    raw_evidence_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    structured_evidence_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    parser_version: str = "1.0.0"

    @model_validator(mode="after")
    def validate_page(self) -> "LowesReviewPageObservation":
        if self.requested_offset != self.observed_offset:
            raise ValueError("Lowe's observed offset conflicts with requested offset")
        native_ids = [row.native_review_id for row in self.reviews if row.native_review_id]
        if len(native_ids) != len(set(native_ids)):
            raise ValueError("Lowe's page contains duplicate native review IDs")
        if self.next_offset is not None and self.next_offset != self.observed_offset + self.page_size:
            raise ValueError("Lowe's pagination changed; refusing to guess offset progression")
        return self


class LowesReviewSourceAdapter(SourceAdapter):
    """Brand-neutral parser for browser-retained Lowe's review evidence."""

    parser_version = "1.0.0"

    def __init__(self) -> None:
        super().__init__(
            SourceAdapterConfig(
                adapter_key="lowes-us-reviews",
                source_name=LOWES_SOURCE_NAME,
                market_code="US",
                collection_method=CollectionMethod.BROWSER_REQUIRED,
                capabilities=AdapterCapabilities(
                    pagination=True,
                    product_parsing=True,
                    identifier_extraction=True,
                    listing_discovery=True,
                    review_discovery=True,
                    checkpoints=True,
                    raw_evidence_fixtures=True,
                ),
            )
        )

    def discover_catalog_page(self, cursor: str | None = None) -> DiscoveryPage:
        return DiscoveryPage(items=[], is_complete=True)

    def parse_product(self, evidence: RawEvidenceFixture) -> CollectedProduct:
        target = LowesReviewTarget.model_validate(evidence.metadata["target"])
        page = self.parse_review_page(
            evidence.payload,
            target=target,
            requested_offset=int(evidence.metadata.get("requested_offset", 0)),
            captured_at=evidence.captured_at,
        )
        listing = page.listing
        return CollectedProduct(
            source_name=LOWES_SOURCE_NAME,
            brand_name=listing.brand_name,
            title=listing.title,
            url=listing.canonical_url,
            source_product_id=listing.lowes_item_id,
            retailer_item_id=listing.lowes_item_id,
            retailer_model_id=listing.lowes_product_id,
            model_number=listing.model_number,
            manufacturer_sku=listing.manufacturer_part_number,
            category_text=target.category_name,
            price=listing.price,
            currency_code=listing.currency_code,
            rating=listing.aggregate_rating,
            review_count=listing.aggregate_review_count,
            availability_status=listing.availability,
            collected_at=listing.observed_at,
            raw_metadata={
                "raw_evidence_sha256": page.raw_evidence_sha256,
                "structured_evidence_sha256": page.structured_evidence_sha256,
                "parser_version": self.parser_version,
            },
        )

    def parse_review_page(
        self,
        payload: str | bytes | dict[str, Any],
        *,
        target: LowesReviewTarget,
        requested_offset: int,
        captured_at: datetime,
    ) -> LowesReviewPageObservation:
        if isinstance(payload, dict):
            data = payload
            raw_bytes = _canonical_json_bytes(payload)
        else:
            raw_bytes = payload.encode("utf-8") if isinstance(payload, str) else payload
            data = json.loads(raw_bytes.decode("utf-8"))
        if data.get("source") != LOWES_SOURCE_NAME:
            raise LowesEvidenceConflict("structured evidence source is not Lowe's")
        if str(data.get("lowes_product_id")) != target.lowes_product_id:
            raise LowesEvidenceConflict("structured evidence product ID conflicts with target")
        if str(data.get("lowes_item_id")) != target.lowes_item_id:
            raise LowesEvidenceConflict("structured evidence item ID conflicts with target")
        if int(data.get("offset") or 0) != requested_offset:
            raise LowesEvidenceConflict("structured evidence offset conflicts with request")
        raw_hash = str(data.get("raw_evidence_sha256") or "")
        if len(raw_hash) != 64:
            raise LowesReviewAdapterError("raw browser evidence SHA-256 is required")

        listing_payload = _mapping(data.get("listing"))
        listing_url = str(listing_payload.get("canonical_url") or target.product_url)
        if listing_url.rstrip("/").split("/")[-1] != target.lowes_product_id:
            raise LowesEvidenceConflict("listing URL conflicts with governed Lowe's product ID")
        source_model = _text(listing_payload.get("model_number"))
        governed = {
            normalize_lowes_identifier(item.value)
            for item in target.manufacturer_identifiers
            if item.identifier_type in {IdentifierType.MANUFACTURER_MODEL, IdentifierType.MPN}
        }
        if source_model and normalize_lowes_identifier(source_model) not in governed:
            raise LowesEvidenceConflict("observed listing model is not a governed identifier")

        reviews = tuple(LowesReviewObservation.model_validate(row) for row in _list(data.get("reviews")))
        return LowesReviewPageObservation(
            listing=LowesListingObservation(
                lowes_product_id=target.lowes_product_id,
                lowes_item_id=target.lowes_item_id,
                canonical_url=listing_url,
                title=_required_text(listing_payload.get("title"), "listing title"),
                brand_name=target.brand_name,
                model_number=source_model,
                manufacturer_part_number=_text(listing_payload.get("manufacturer_part_number")),
                pack_quantity=_integer(listing_payload.get("pack_quantity")) or target.pack_quantity,
                seller=_text(listing_payload.get("seller")),
                price=listing_payload.get("price"),
                currency_code=str(listing_payload.get("currency_code") or "USD"),
                availability=listing_payload.get("availability") or AvailabilityStatus.UNKNOWN,
                aggregate_rating=listing_payload.get("aggregate_rating"),
                aggregate_review_count=listing_payload.get("aggregate_review_count"),
                observed_at=captured_at,
            ),
            requested_offset=requested_offset,
            observed_offset=int(data["offset"]),
            page_size=int(data["page_size"]),
            next_offset=_integer(data.get("next_offset")),
            total_results=_integer(data.get("total_results")),
            reviews=reviews,
            source_url=str(data.get("source_url") or target.product_url),
            captured_at=captured_at,
            raw_evidence_sha256=raw_hash,
            structured_evidence_sha256=hashlib.sha256(raw_bytes).hexdigest(),
            parser_version=self.parser_version,
        )


def _canonical_json_bytes(payload: dict[str, Any]) -> bytes:
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def _mapping(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def _text(value: Any) -> str | None:
    if value is None:
        return None
    cleaned = " ".join(str(value).split())
    return cleaned or None


def _required_text(value: Any, field: str) -> str:
    cleaned = _text(value)
    if not cleaned:
        raise LowesReviewAdapterError(f"Lowe's structured evidence is missing {field}")
    return cleaned


def _integer(value: Any) -> int | None:
    if value is None or value == "":
        return None
    return int(value)


def _source_date(value: object) -> object:
    if not isinstance(value, str):
        return value
    cleaned = value.strip()
    for pattern in ("%B %d, %Y", "%b %d, %Y"):
        try:
            return datetime.strptime(cleaned, pattern).date()
        except ValueError:
            pass
    return value
