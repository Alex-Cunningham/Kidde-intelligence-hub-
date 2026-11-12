from __future__ import annotations

import hashlib
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, HttpUrl, computed_field, model_validator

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


HOME_DEPOT_SOURCE_NAME = "Home Depot US"
HOME_DEPOT_REVIEW_NAMESPACE = "Home Depot US"
HOME_DEPOT_HOSTS = {"homedepot.com", "www.homedepot.com"}


class HomeDepotReviewAdapterError(RuntimeError):
    pass


class HomeDepotEvidenceConflict(HomeDepotReviewAdapterError):
    pass


class HomeDepotReviewTarget(BaseModel):
    """Locked Home Depot target whose identity comes from governed identifiers."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    internet_id: str = Field(pattern=r"^[0-9]+$", max_length=30)
    store_sku: str | None = Field(default=None, max_length=100)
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
    def validate_exact_identity(self) -> "HomeDepotReviewTarget":
        if self.mapping_status != ReviewSkuMappingStatus.EXACT:
            raise ValueError("Home Depot production targets must be exact")
        if self.pack_quantity != 1:
            raise ValueError("Home Depot Wave 1 only permits governed single-unit listings")
        if str(self.product_url).rstrip("/").split("/")[-1] != self.internet_id:
            raise ValueError("Home Depot product URL must end with the governed Internet ID")
        if not any(
            item.identifier_type in {IdentifierType.MANUFACTURER_MODEL, IdentifierType.MPN}
            and item.mapping_status == "confirmed"
            for item in self.manufacturer_identifiers
        ):
            raise ValueError("exact Home Depot target requires a confirmed model or MPN")
        return self


class HomeDepotListingObservation(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, frozen=True)

    internet_id: str
    store_sku: str | None = None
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


class HomeDepotReviewObservation(BaseModel):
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
    syndication_status: bool | None = None
    origin_source: str | None = Field(default=None, max_length=500)
    origin_review_id: str | None = Field(default=None, max_length=500)
    reviewed_product_name: str | None = Field(default=None, max_length=1000)
    reviewed_internet_id: str | None = Field(default=None, max_length=30)
    reviewed_model: str | None = Field(default=None, max_length=500)
    reviewed_pack_quantity: int | None = Field(default=None, ge=1)
    raw_metadata: dict[str, Any] = Field(default_factory=dict)

    @computed_field
    @property
    def deduplication_key(self) -> tuple[str, str] | None:
        if not self.native_review_id:
            return None
        return (HOME_DEPOT_REVIEW_NAMESPACE, self.native_review_id)


class HomeDepotReviewPageObservation(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, frozen=True)

    listing: HomeDepotListingObservation
    requested_page: int = Field(ge=1)
    observed_page: int = Field(ge=1)
    next_page: int | None = Field(default=None, ge=1)
    total_pages: int | None = Field(default=None, ge=1)
    reviews: tuple[HomeDepotReviewObservation, ...]
    source_url: HttpUrl
    captured_at: datetime
    raw_evidence_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    structured_evidence_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    parser_version: str = "1.0.0"

    @model_validator(mode="after")
    def validate_page(self) -> "HomeDepotReviewPageObservation":
        if self.requested_page != self.observed_page:
            raise ValueError("Home Depot observed page conflicts with requested page")
        ids = [row.native_review_id for row in self.reviews if row.native_review_id]
        if len(ids) != len(set(ids)):
            raise ValueError("Home Depot page contains duplicate native review IDs")
        if self.next_page is not None and self.next_page != self.observed_page + 1:
            raise ValueError("Home Depot pagination changed; refusing to guess progression")
        return self


class HomeDepotReviewSourceAdapter(SourceAdapter):
    """Brand-neutral parser for browser-retained Home Depot review evidence."""

    parser_version = "1.0.0"

    def __init__(self) -> None:
        super().__init__(
            SourceAdapterConfig(
                adapter_key="home-depot-us-reviews",
                source_name=HOME_DEPOT_SOURCE_NAME,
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
        target = HomeDepotReviewTarget.model_validate(evidence.metadata["target"])
        page = self.parse_review_page(
            evidence.payload,
            target=target,
            requested_page=int(evidence.metadata.get("requested_page", 1)),
            captured_at=evidence.captured_at,
        )
        listing = page.listing
        return CollectedProduct(
            source_name=HOME_DEPOT_SOURCE_NAME,
            brand_name=listing.brand_name,
            title=listing.title,
            url=listing.canonical_url,
            source_product_id=listing.internet_id,
            retailer_item_id=listing.internet_id,
            retailer_model_id=listing.store_sku,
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
        target: HomeDepotReviewTarget,
        requested_page: int,
        captured_at: datetime,
    ) -> HomeDepotReviewPageObservation:
        if isinstance(payload, dict):
            data = payload
            raw_bytes = _canonical_json_bytes(payload)
        else:
            raw_bytes = payload.encode("utf-8") if isinstance(payload, str) else payload
            import json

            data = json.loads(raw_bytes.decode("utf-8"))
        if data.get("source") != HOME_DEPOT_SOURCE_NAME:
            raise HomeDepotEvidenceConflict("structured evidence source is not Home Depot US")
        if str(data.get("internet_id")) != target.internet_id:
            raise HomeDepotEvidenceConflict("structured evidence Internet ID conflicts with target")
        if int(data.get("page_number") or 0) != requested_page:
            raise HomeDepotEvidenceConflict("structured evidence page conflicts with requested page")
        raw_hash = str(data.get("raw_evidence_sha256") or "")
        if len(raw_hash) != 64:
            raise HomeDepotReviewAdapterError("raw browser evidence SHA-256 is required")

        listing_payload = _mapping(data.get("listing"))
        listing_url = str(listing_payload.get("canonical_url") or target.product_url)
        if listing_url.rstrip("/").split("/")[-1] != target.internet_id:
            raise HomeDepotEvidenceConflict("listing canonical URL conflicts with target Internet ID")
        source_model = _text(listing_payload.get("model_number"))
        governed = {
            item.normalized_value.casefold()
            for item in target.manufacturer_identifiers
            if item.identifier_type in {IdentifierType.MANUFACTURER_MODEL, IdentifierType.MPN}
        }
        if source_model and source_model.casefold() not in governed:
            raise HomeDepotEvidenceConflict("observed listing model is not a governed identifier")

        reviews = tuple(HomeDepotReviewObservation.model_validate(row) for row in _list(data.get("reviews")))
        return HomeDepotReviewPageObservation(
            listing=HomeDepotListingObservation(
                internet_id=target.internet_id,
                store_sku=_text(listing_payload.get("store_sku")) or target.store_sku,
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
            requested_page=requested_page,
            observed_page=int(data["page_number"]),
            next_page=_integer(data.get("next_page")),
            total_pages=_integer(data.get("total_pages")),
            reviews=reviews,
            source_url=str(data.get("source_url") or target.product_url),
            captured_at=captured_at,
            raw_evidence_sha256=raw_hash,
            structured_evidence_sha256=hashlib.sha256(raw_bytes).hexdigest(),
            parser_version=self.parser_version,
        )


def _canonical_json_bytes(payload: dict[str, Any]) -> bytes:
    import json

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
        raise HomeDepotReviewAdapterError(f"Home Depot structured evidence is missing {field}")
    return cleaned


def _integer(value: Any) -> int | None:
    if value is None or value == "":
        return None
    return int(value)
