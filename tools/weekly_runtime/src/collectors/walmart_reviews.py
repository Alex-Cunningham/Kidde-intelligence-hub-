from __future__ import annotations

import hashlib
import json
import re
import time
from collections.abc import Callable
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlencode, urlsplit, urlunsplit

import requests
from bs4 import BeautifulSoup
from pydantic import BaseModel, ConfigDict, Field, HttpUrl, computed_field, field_validator, model_validator

from src.collectors.adapter_contract import (
    AdapterCapabilities,
    CollectionMethod,
    DiscoveryPage,
    RawEvidenceFixture,
    SourceAdapter,
    SourceAdapterConfig,
)
from src.models.evidence import RatingEvidenceType, ReviewSkuMappingStatus
from src.models.portfolio import (
    EvidenceDatasetContract,
    GovernedReviewBatchContract,
    GovernedReviewItemContract,
    IdentifierType,
    SkuIdentifierContract,
)
from src.models.products import AvailabilityStatus, CollectedProduct


WALMART_SOURCE_NAME = "Walmart"
WALMART_REVIEW_NAMESPACE = "Walmart"
WALMART_HOST = "www.walmart.com"
WALMART_CHECKPOINT_SCHEMA_VERSION = 1
TRANSIENT_HTTP_STATUSES = {408, 425, 429, 500, 502, 503, 504}
BLOCKED_HTTP_STATUSES = {401, 403}
CHALLENGE_MARKERS = ("robot or human?", "verify you are human", "access denied")


class WalmartReviewAdapterError(RuntimeError):
    pass


class WalmartAccessBlocked(WalmartReviewAdapterError):
    pass


class WalmartTransientError(WalmartReviewAdapterError):
    pass


class WalmartEvidenceConflict(WalmartReviewAdapterError):
    pass


class WalmartPaginationStatus(str):
    VALID = "valid"
    COMPLETE = "complete"
    MISSING = "missing"
    CHANGED = "changed"
    MAX_PAGES = "max_pages"


class WalmartReviewTarget(BaseModel):
    """Governed listing target; brand and manufacturer identity are never title-inferred."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    item_id: str = Field(pattern=r"^[0-9]+$", max_length=30)
    brand_name: str = Field(min_length=1, max_length=200)
    product_name: str = Field(min_length=1, max_length=500)
    category_name: str | None = Field(default=None, max_length=200)
    canonical_sku_candidate: str = Field(min_length=1, max_length=500)
    manufacturer_identifiers: list[SkuIdentifierContract] = Field(min_length=1)
    canonical_product_sku_id: int | None = Field(default=None, gt=0)
    mapping_status: ReviewSkuMappingStatus = ReviewSkuMappingStatus.CANDIDATE
    mapping_confidence: Decimal | None = Field(default=None, ge=0, le=1)
    variant: str | None = Field(default=None, max_length=500)
    pack_quantity: int | None = Field(default=None, ge=1)
    governance_notes: str | None = Field(default=None, max_length=2000)

    @model_validator(mode="after")
    def validate_mapping(self) -> "WalmartReviewTarget":
        if self.mapping_status == ReviewSkuMappingStatus.EXACT and self.canonical_product_sku_id is None:
            raise ValueError("exact Walmart target mapping requires canonical_product_sku_id")
        if self.mapping_status == ReviewSkuMappingStatus.EXACT:
            if not any(
                identifier.identifier_type
                in {IdentifierType.MANUFACTURER_MODEL, IdentifierType.MPN, IdentifierType.GTIN, IdentifierType.UPC}
                and identifier.mapping_status == "confirmed"
                for identifier in self.manufacturer_identifiers
            ):
                raise ValueError("exact Walmart target mapping requires a confirmed deterministic manufacturer identifier")
        return self

    @computed_field
    @property
    def review_url(self) -> str:
        return f"https://{WALMART_HOST}/reviews/product/{self.item_id}"


class WalmartListingObservation(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, frozen=True)

    item_id: str
    canonical_url: HttpUrl
    title: str
    brand_name: str
    manufacturer_identifiers: tuple[SkuIdentifierContract, ...]
    variant: str | None = None
    pack_quantity: int | None = Field(default=None, ge=1)
    seller: str | None = None
    fulfillment: str | None = None
    price: Decimal | None = Field(default=None, ge=0)
    currency_code: str = "USD"
    availability: AvailabilityStatus = AvailabilityStatus.UNKNOWN
    aggregate_rating: Decimal | None = Field(default=None, ge=0, le=5)
    aggregate_rating_count: int | None = Field(default=None, ge=0)
    aggregate_review_count: int | None = Field(default=None, ge=0)
    observed_at: datetime


class WalmartReviewObservation(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, frozen=True)

    native_review_id: str | None = Field(default=None, max_length=500)
    provider_review_reference: str | None = Field(default=None, max_length=500)
    review_date: date | None = None
    title: str | None = Field(default=None, max_length=1000)
    body: str | None = None
    rating: Decimal | None = Field(default=None, ge=0, le=5)
    reviewer_display_name: str | None = Field(default=None, max_length=500)
    verified_purchase: bool | None = None
    incentivized: bool | None = None
    syndication_status: bool | None = None
    origin_provider: str | None = Field(default=None, max_length=300)
    origin_source: str | None = Field(default=None, max_length=500)
    origin_review_id: str | None = Field(default=None, max_length=500)
    reviewed_item_id: str | None = Field(default=None, max_length=100)
    reviewed_product_name: str | None = Field(default=None, max_length=1000)
    reviewed_variant: dict[str, str] = Field(default_factory=dict)
    seller: str | None = Field(default=None, max_length=500)
    fulfillment: str | None = Field(default=None, max_length=500)
    raw_metadata: dict[str, Any] = Field(default_factory=dict)

    @computed_field
    @property
    def walmart_deduplication_key(self) -> tuple[str, str] | None:
        if not self.native_review_id:
            return None
        return (WALMART_REVIEW_NAMESPACE, self.native_review_id)


class WalmartReviewPageObservation(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, frozen=True)

    listing: WalmartListingObservation
    requested_page: int = Field(ge=1)
    observed_page: int | None = Field(default=None, ge=1)
    page_span: str | None = None
    next_page: int | None = Field(default=None, ge=1)
    pagination_status: str
    reviews: tuple[WalmartReviewObservation, ...]
    source_url: HttpUrl
    captured_at: datetime
    evidence_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    parser_version: str = "1.0.0"

    @model_validator(mode="after")
    def validate_page(self) -> "WalmartReviewPageObservation":
        if self.observed_page is not None and self.observed_page != self.requested_page:
            raise ValueError(
                f"requested page {self.requested_page} but source identified page {self.observed_page}"
            )
        ids = [review.native_review_id for review in self.reviews if review.native_review_id]
        if len(ids) != len(set(ids)):
            raise ValueError("Walmart page contains duplicate native review IDs")
        return self


class WalmartCaptureResult(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    target: WalmartReviewTarget
    pages: tuple[WalmartReviewPageObservation, ...]
    skipped_checkpoint_pages: int = 0
    fetched_pages: int = 0
    stop_reason: str

    @computed_field
    @property
    def reviews(self) -> tuple[WalmartReviewObservation, ...]:
        output: list[WalmartReviewObservation] = []
        seen: set[tuple[str, str]] = set()
        for page in self.pages:
            for review in page.reviews:
                key = review.walmart_deduplication_key
                if key is not None and key in seen:
                    continue
                if key is not None:
                    seen.add(key)
                output.append(review)
        return tuple(output)


class WalmartReviewSourceAdapter(SourceAdapter):
    """Brand-neutral Walmart review parser and governed V2 batch transformer."""

    parser_version = "1.0.0"

    def __init__(self) -> None:
        super().__init__(
            SourceAdapterConfig(
                adapter_key="walmart-us-reviews",
                source_name=WALMART_SOURCE_NAME,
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
        target_payload = evidence.metadata.get("target")
        if not isinstance(target_payload, dict):
            raise ValueError("Walmart product parsing requires governed target metadata")
        target = WalmartReviewTarget.model_validate(target_payload)
        page = self.parse_review_page(
            _fixture_payload_text(evidence.payload),
            target=target,
            source_url=str(evidence.source_url or target.review_url),
            requested_page=int(evidence.metadata.get("requested_page") or 1),
            captured_at=evidence.captured_at,
        )
        listing = page.listing
        return CollectedProduct(
            source_name=WALMART_SOURCE_NAME,
            brand_name=listing.brand_name,
            title=listing.title,
            url=listing.canonical_url,
            source_product_id=listing.item_id,
            retailer_item_id=listing.item_id,
            model_number=_identifier_value(listing.manufacturer_identifiers, IdentifierType.MANUFACTURER_MODEL),
            manufacturer_sku=_identifier_value(listing.manufacturer_identifiers, IdentifierType.MPN),
            gtin=(
                _identifier_value(listing.manufacturer_identifiers, IdentifierType.GTIN)
                or _identifier_value(listing.manufacturer_identifiers, IdentifierType.UPC)
            ),
            category_text=target.category_name,
            price=listing.price,
            currency_code=listing.currency_code,
            rating=listing.aggregate_rating,
            review_count=listing.aggregate_review_count,
            availability_status=listing.availability,
            collected_at=listing.observed_at,
            raw_metadata={
                "aggregate_rating_count": listing.aggregate_rating_count,
                "seller": listing.seller,
                "fulfillment": listing.fulfillment,
                "variant": listing.variant,
                "pack_quantity": listing.pack_quantity,
                "evidence_sha256": page.evidence_sha256,
                "collector_name": "walmart_review_source",
                "parser_version": self.parser_version,
            },
        )

    def parse_review_page(
        self,
        payload: str | bytes,
        *,
        target: WalmartReviewTarget,
        source_url: str,
        requested_page: int,
        captured_at: datetime,
    ) -> WalmartReviewPageObservation:
        raw_bytes = payload.encode("utf-8") if isinstance(payload, str) else payload
        text = raw_bytes.decode("utf-8")
        if _looks_like_challenge(text):
            raise WalmartAccessBlocked("Walmart returned an access challenge; collection stopped without circumvention")
        next_data = _extract_next_data(text)
        data = _mapping(_dig(next_data, "props", "pageProps", "initialData", "data"))
        product = _mapping(data.get("product"))
        reviews_payload = _mapping(data.get("reviews"))
        if not product or not reviews_payload:
            raise WalmartReviewAdapterError("Walmart evidence is missing product or reviews structured data")

        canonical_url = _canonical_walmart_url(product.get("canonicalUrl"), target.item_id)
        if _item_id_from_url(canonical_url) != target.item_id:
            raise WalmartEvidenceConflict("Walmart canonical URL item ID conflicts with governed target")
        title = _clean_text(product.get("name"))
        if not title:
            raise WalmartReviewAdapterError("Walmart product structured data is missing title")

        pagination = _mapping(reviews_payload.get("pagination"))
        observed_page = _page_number(reviews_payload.get("activePage"))
        if observed_page is None:
            observed_page = _active_page(pagination) or requested_page
        next_page = _next_page(pagination)
        page_span = _clean_text(pagination.get("currentSpan"))
        pagination_status = _pagination_status(
            requested_page=requested_page,
            next_page=next_page,
            page_span=page_span,
            aggregate_review_count=_integer(
                reviews_payload.get("reviewsWithTextCount")
                or reviews_payload.get("filteredReviewsCount")
            ),
            page_review_count=len(_list(reviews_payload.get("customerReviews"))),
        )

        parsed_reviews = tuple(
            _parse_review(row)
            for row in _list(reviews_payload.get("customerReviews"))
            if isinstance(row, dict)
        )
        listing = WalmartListingObservation(
            item_id=target.item_id,
            canonical_url=canonical_url,
            title=title,
            brand_name=target.brand_name,
            manufacturer_identifiers=tuple(target.manufacturer_identifiers),
            variant=target.variant,
            pack_quantity=target.pack_quantity,
            seller=_clean_text(product.get("sellerName")),
            fulfillment=_listing_fulfillment(parsed_reviews),
            price=_decimal(_dig(product, "priceInfo", "currentPrice", "price")),
            currency_code="USD",
            availability=_availability(product.get("availabilityStatus")),
            aggregate_rating=_decimal(
                reviews_payload.get("averageOverallRating")
                or reviews_payload.get("roundedAverageOverallRating")
            ),
            aggregate_rating_count=_integer(reviews_payload.get("totalReviewCount")),
            aggregate_review_count=_integer(
                reviews_payload.get("reviewsWithTextCount")
                or reviews_payload.get("filteredReviewsCount")
            ),
            observed_at=captured_at,
        )
        return WalmartReviewPageObservation(
            listing=listing,
            requested_page=requested_page,
            observed_page=observed_page,
            page_span=page_span,
            next_page=next_page,
            pagination_status=pagination_status,
            reviews=parsed_reviews,
            source_url=source_url,
            captured_at=captured_at,
            evidence_sha256=hashlib.sha256(raw_bytes).hexdigest(),
            parser_version=self.parser_version,
        )

    def build_governed_batch(
        self,
        results: list[WalmartCaptureResult],
        *,
        batch_key: str,
        batch_name: str,
        collected_at: datetime,
        evidence_root: Path,
    ) -> GovernedReviewBatchContract:
        reviews: list[GovernedReviewItemContract] = []
        seen_native_ids: set[str] = set()
        for result in results:
            target = result.target
            retailer_identifier = SkuIdentifierContract(
                identifier_type=IdentifierType.RETAILER_ITEM_ID,
                value=target.item_id,
                source_name=WALMART_SOURCE_NAME,
                market_code="US",
                mapping_status="confirmed",
            )
            identifiers = [*target.manufacturer_identifiers, retailer_identifier]
            for page in result.pages:
                evidence_path = WalmartRawEvidenceStore(evidence_root).find_page(
                    target.item_id, page.requested_page, page.evidence_sha256
                )
                for review in page.reviews:
                    if not review.native_review_id:
                        continue
                    if review.native_review_id in seen_native_ids:
                        continue
                    seen_native_ids.add(review.native_review_id)
                    reviews.append(
                        GovernedReviewItemContract(
                            review_key=f"walmart:{review.native_review_id}",
                            brand_name=target.brand_name,
                            product_name=target.product_name,
                            category_name=target.category_name,
                            listing_url=str(page.listing.canonical_url),
                            review_url=str(page.source_url),
                            external_review_id=review.native_review_id,
                            sku_identifiers=identifiers,
                            canonical_product_sku_id=target.canonical_product_sku_id,
                            mapping_status=target.mapping_status,
                            mapping_confidence=target.mapping_confidence,
                            reviewer_display_name=review.reviewer_display_name,
                            title=review.title,
                            body=review.body,
                            rating=review.rating,
                            rating_scale=Decimal("5"),
                            rating_evidence_type=(
                                RatingEvidenceType.SOURCE_OBSERVED
                                if review.rating is not None
                                else RatingEvidenceType.MISSING
                            ),
                            rating_evidence_notes=(
                                None if review.rating is not None else "Walmart did not expose an individual rating"
                            ),
                            review_date=review.review_date,
                            collected_at=page.captured_at,
                            is_incentivized=review.incentivized,
                            is_verified_purchase=review.verified_purchase,
                            raw_evidence_reference=str(evidence_path),
                            raw_evidence={
                                "evidence_sha256": page.evidence_sha256,
                                "page_number": page.requested_page,
                                "destination_source": WALMART_SOURCE_NAME,
                                "destination_item_id": target.item_id,
                                "review_namespace": WALMART_REVIEW_NAMESPACE,
                                "provider_review_reference": review.provider_review_reference,
                                "syndication_status": review.syndication_status,
                                "origin_provider": review.origin_provider,
                                "origin_source": review.origin_source,
                                "origin_review_id": review.origin_review_id,
                                "reviewed_item_id": review.reviewed_item_id,
                                "reviewed_product_name": review.reviewed_product_name,
                                "reviewed_variant": review.reviewed_variant,
                                "seller": review.seller,
                                "fulfillment": review.fulfillment,
                                "walmart_business_reuse_key": f"{WALMART_REVIEW_NAMESPACE}:{review.native_review_id}",
                            },
                        )
                    )
        return GovernedReviewBatchContract(
            batch_key=batch_key,
            batch_name=batch_name,
            source_name=WALMART_SOURCE_NAME,
            market_code="US",
            collection_method="browser",
            collected_at=collected_at,
            dataset=EvidenceDatasetContract(
                dataset_key=batch_key,
                dataset_name=batch_name,
                dataset_type="review_batch",
                dataset_status="draft",
                provenance={
                    "purpose": "bounded capability validation",
                    "production_collection": False,
                    "max_review_pages_per_listing": 2,
                },
            ),
            provenance_url="https://www.walmart.com/",
            reviews=reviews,
            metadata={
                "adapter_key": self.config.adapter_key,
                "parser_version": self.parser_version,
                "review_deduplication_key": "(Walmart, native_review_id)",
                "walmart_business_review_namespace": WALMART_REVIEW_NAMESPACE,
                "azure_written": False,
            },
        )


class WalmartRawEvidenceStore:
    """Content-addressed immutable raw evidence files."""

    def __init__(self, root: Path) -> None:
        self.root = root

    def persist(self, item_id: str, page_number: int, payload: str | bytes) -> tuple[Path, str]:
        raw_bytes = payload.encode("utf-8") if isinstance(payload, str) else payload
        sha256 = hashlib.sha256(raw_bytes).hexdigest()
        directory = self.root / item_id
        directory.mkdir(parents=True, exist_ok=True)
        suffix = ".json" if raw_bytes.lstrip().startswith(b"{") else ".html"
        path = directory / f"page-{page_number:03d}-{sha256}{suffix}"
        existing_pages = tuple(directory.glob(f"page-{page_number:03d}-*.*"))
        for existing in existing_pages:
            existing_hash = _file_sha256(existing)
            if existing_hash == sha256:
                return existing, sha256
            raise WalmartEvidenceConflict(
                f"immutable Walmart evidence conflict for item {item_id} page {page_number}"
            )
        try:
            with path.open("xb") as stream:
                stream.write(raw_bytes)
        except FileExistsError:
            if _file_sha256(path) != sha256:
                raise WalmartEvidenceConflict(f"existing evidence content differs: {path}")
        if _file_sha256(path) != sha256:
            raise WalmartEvidenceConflict(f"persisted evidence failed hash validation: {path}")
        return path, sha256

    def find_page(self, item_id: str, page_number: int, sha256: str) -> Path:
        matches = tuple((self.root / item_id).glob(f"page-{page_number:03d}-{sha256}.*"))
        if len(matches) != 1 or _file_sha256(matches[0]) != sha256:
            raise WalmartEvidenceConflict(
                f"checkpoint evidence missing, ambiguous, or changed for item {item_id} page {page_number}"
            )
        return matches[0]


class WalmartReviewCheckpoint:
    """Page-level checkpoint committed only after immutable evidence persistence."""

    def __init__(self, path: Path, *, batch_key: str) -> None:
        self.path = path
        self.batch_key = batch_key
        self.payload = self._load()

    def _load(self) -> dict[str, Any]:
        if not self.path.exists():
            return {
                "schema_version": WALMART_CHECKPOINT_SCHEMA_VERSION,
                "batch_key": self.batch_key,
                "listings": {},
            }
        payload = json.loads(self.path.read_text(encoding="utf-8"))
        if payload.get("schema_version") != WALMART_CHECKPOINT_SCHEMA_VERSION:
            raise WalmartEvidenceConflict("unsupported Walmart checkpoint schema")
        if payload.get("batch_key") != self.batch_key:
            raise WalmartEvidenceConflict("Walmart checkpoint batch key mismatch")
        if not isinstance(payload.get("listings"), dict):
            raise WalmartEvidenceConflict("invalid Walmart checkpoint listings")
        return payload

    def successful_page(self, item_id: str, page_number: int) -> dict[str, Any] | None:
        listing = self.payload["listings"].get(item_id, {})
        pages = listing.get("pages", {}) if isinstance(listing, dict) else {}
        page = pages.get(str(page_number)) if isinstance(pages, dict) else None
        return page if isinstance(page, dict) and page.get("status") == "succeeded" else None

    def record_success(
        self,
        *,
        target: WalmartReviewTarget,
        page: WalmartReviewPageObservation,
        evidence_path: Path,
    ) -> None:
        if not evidence_path.exists() or _file_sha256(evidence_path) != page.evidence_sha256:
            raise WalmartEvidenceConflict("raw evidence must be persisted and hash-verified before checkpoint")
        listing = self.payload["listings"].setdefault(
            target.item_id,
            {"brand_name": target.brand_name, "pages": {}},
        )
        if listing.get("brand_name") != target.brand_name:
            raise WalmartEvidenceConflict("Walmart checkpoint item is assigned to a different brand")
        page_key = str(page.requested_page)
        record = {
            "status": "succeeded",
            "source_url": str(page.source_url),
            "evidence_path": str(evidence_path),
            "evidence_sha256": page.evidence_sha256,
            "captured_at": page.captured_at.isoformat(),
            "review_count": len(page.reviews),
            "next_page": page.next_page,
            "pagination_status": page.pagination_status,
            "parser_version": page.parser_version,
        }
        previous = listing["pages"].get(page_key)
        if previous is not None and previous != record:
            raise WalmartEvidenceConflict("successful Walmart checkpoint page is immutable")
        listing["pages"][page_key] = record
        self._save()

    def _save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_suffix(self.path.suffix + ".tmp")
        temporary.write_text(json.dumps(self.payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        temporary.replace(self.path)


class WalmartReviewCollector:
    """Bounded collector with deterministic page order and resumable raw evidence."""

    def __init__(
        self,
        *,
        adapter: WalmartReviewSourceAdapter,
        checkpoint: WalmartReviewCheckpoint,
        evidence_store: WalmartRawEvidenceStore,
        fetch_page: Callable[[str], str | bytes],
        max_pages: int = 2,
        captured_at: Callable[[], datetime] | None = None,
    ) -> None:
        if not 1 <= max_pages <= 100:
            raise ValueError("max_pages must be between 1 and 100")
        self.adapter = adapter
        self.checkpoint = checkpoint
        self.evidence_store = evidence_store
        self.fetch_page = fetch_page
        self.max_pages = max_pages
        self.captured_at = captured_at or (lambda: datetime.now(timezone.utc))

    def collect(self, target: WalmartReviewTarget) -> WalmartCaptureResult:
        pages: list[WalmartReviewPageObservation] = []
        skipped = 0
        fetched = 0
        stop_reason = WalmartPaginationStatus.MAX_PAGES
        for page_number in range(1, self.max_pages + 1):
            checkpoint_page = self.checkpoint.successful_page(target.item_id, page_number)
            if checkpoint_page is not None:
                evidence_path = Path(str(checkpoint_page["evidence_path"]))
                expected_hash = str(checkpoint_page["evidence_sha256"])
                if not evidence_path.exists() or _file_sha256(evidence_path) != expected_hash:
                    raise WalmartEvidenceConflict(
                        f"checkpoint evidence is missing or changed for {target.item_id} page {page_number}"
                    )
                payload = evidence_path.read_bytes()
                parsed = self.adapter.parse_review_page(
                    payload,
                    target=target,
                    source_url=str(checkpoint_page["source_url"]),
                    requested_page=page_number,
                    captured_at=datetime.fromisoformat(str(checkpoint_page["captured_at"])),
                )
                skipped += 1
            else:
                source_url = walmart_review_page_url(target.item_id, page_number)
                payload = self.fetch_page(source_url)
                capture_time = self.captured_at()
                parsed = self.adapter.parse_review_page(
                    payload,
                    target=target,
                    source_url=source_url,
                    requested_page=page_number,
                    captured_at=capture_time,
                )
                evidence_path, evidence_hash = self.evidence_store.persist(
                    target.item_id, page_number, payload
                )
                if evidence_hash != parsed.evidence_sha256:
                    raise WalmartEvidenceConflict("parser and evidence-store hashes differ")
                self.checkpoint.record_success(
                    target=target,
                    page=parsed,
                    evidence_path=evidence_path,
                )
                fetched += 1
            pages.append(parsed)
            if parsed.next_page is None:
                stop_reason = parsed.pagination_status
                break
            if parsed.next_page != page_number + 1:
                stop_reason = WalmartPaginationStatus.CHANGED
                break
        return WalmartCaptureResult(
            target=target,
            pages=tuple(pages),
            skipped_checkpoint_pages=skipped,
            fetched_pages=fetched,
            stop_reason=stop_reason,
        )


class WalmartHttpFetcher:
    """Conservative public HTTP transport; challenges and hard blocks fail closed."""

    def __init__(
        self,
        *,
        timeout_seconds: float = 30,
        request_delay_seconds: float = 2,
        max_retries: int = 2,
        backoff_seconds: float = 2,
        user_agent: str = "KiddeIntelligenceHub/2.0 (bounded public review validation)",
        session: requests.Session | None = None,
        sleeper: Callable[[float], None] = time.sleep,
    ) -> None:
        if request_delay_seconds < 1:
            raise ValueError("Walmart request delay must be at least one second")
        if not 0 <= max_retries <= 5:
            raise ValueError("max_retries must be between zero and five")
        self.timeout_seconds = timeout_seconds
        self.request_delay_seconds = request_delay_seconds
        self.max_retries = max_retries
        self.backoff_seconds = backoff_seconds
        self.sleeper = sleeper
        self.session = session or requests.Session()
        self.session.headers.update(
            {
                "User-Agent": user_agent,
                "Accept": "text/html,application/xhtml+xml",
                "Accept-Language": "en-US,en;q=0.8",
            }
        )
        self._last_request_at = 0.0

    def __call__(self, url: str) -> bytes:
        _validate_walmart_review_url(url)
        for attempt in range(self.max_retries + 1):
            elapsed = time.monotonic() - self._last_request_at
            if elapsed < self.request_delay_seconds:
                self.sleeper(self.request_delay_seconds - elapsed)
            try:
                response = self.session.get(url, timeout=self.timeout_seconds)
                self._last_request_at = time.monotonic()
            except requests.RequestException as exc:
                if attempt >= self.max_retries:
                    raise WalmartTransientError(f"Walmart request failed after bounded retries: {type(exc).__name__}") from exc
                self.sleeper(self.backoff_seconds * (2**attempt))
                continue
            if response.status_code in BLOCKED_HTTP_STATUSES:
                raise WalmartAccessBlocked(
                    f"Walmart returned HTTP {response.status_code}; collection stopped without circumvention"
                )
            if response.status_code in TRANSIENT_HTTP_STATUSES:
                if attempt >= self.max_retries:
                    raise WalmartTransientError(
                        f"Walmart returned HTTP {response.status_code} after bounded retries"
                    )
                retry_after = _retry_after_seconds(response.headers.get("Retry-After"))
                self.sleeper(retry_after if retry_after is not None else self.backoff_seconds * (2**attempt))
                continue
            try:
                response.raise_for_status()
            except requests.RequestException as exc:
                raise WalmartReviewAdapterError(f"Walmart returned HTTP {response.status_code}") from exc
            if _looks_like_challenge(response.text):
                raise WalmartAccessBlocked(
                    "Walmart returned an access challenge; collection stopped without circumvention"
                )
            return response.content
        raise WalmartTransientError("Walmart bounded retry loop exhausted")


def walmart_review_page_url(item_id: str, page_number: int) -> str:
    if not re.fullmatch(r"[0-9]+", item_id):
        raise ValueError("Walmart item ID must be numeric")
    if page_number < 1:
        raise ValueError("Walmart page number must be positive")
    query = urlencode({"sort": "relevancy", "page": page_number})
    return f"https://{WALMART_HOST}/reviews/product/{item_id}?{query}"


def walmart_business_reuses_consumer_review(
    *, source_name: str, native_review_id: str
) -> tuple[str, str]:
    if source_name.casefold() not in {"walmart", "walmart business"}:
        raise ValueError("source is outside the Walmart review namespace")
    return (WALMART_REVIEW_NAMESPACE, native_review_id)


def _extract_next_data(text: str) -> dict[str, Any]:
    stripped = text.lstrip()
    if stripped.startswith("{"):
        payload = json.loads(text)
        if isinstance(payload, dict):
            return payload
    soup = BeautifulSoup(text, "html.parser")
    script = soup.select_one("script#__NEXT_DATA__")
    if script is None:
        raise WalmartReviewAdapterError("Walmart evidence does not contain __NEXT_DATA__")
    try:
        payload = json.loads(script.string or script.get_text())
    except json.JSONDecodeError as exc:
        raise WalmartReviewAdapterError("Walmart __NEXT_DATA__ is invalid JSON") from exc
    if not isinstance(payload, dict):
        raise WalmartReviewAdapterError("Walmart __NEXT_DATA__ root must be an object")
    return payload


def _parse_review(row: dict[str, Any]) -> WalmartReviewObservation:
    badge_text = " | ".join(_flatten_strings([row.get("badges"), row.get("userBadges")])).casefold()
    verified = True if "verified purchase" in badge_text else None
    incentivized_terms = ("incentiv", "promotion", "reviewer program", "sampling")
    incentivized = True if any(term in badge_text for term in incentivized_terms) else None
    origin_source = _syndication_source(row.get("syndicationSource"))
    syndicated = True if origin_source else (False if row.get("syndicationSource") == "" else None)
    provider_reference = _clean_text(row.get("reviewReferenceId"))
    return WalmartReviewObservation(
        native_review_id=_clean_text(row.get("reviewId")),
        provider_review_reference=provider_reference,
        review_date=_date(row.get("reviewSubmissionTime")),
        title=_clean_text(row.get("reviewTitle")),
        body=_clean_text(row.get("reviewText")),
        rating=_decimal(row.get("rating")),
        reviewer_display_name=_clean_text(row.get("userNickname")),
        verified_purchase=verified,
        incentivized=incentivized,
        syndication_status=syndicated,
        origin_provider=_clean_text(row.get("externalSource")),
        origin_source=origin_source,
        origin_review_id=provider_reference if origin_source else None,
        reviewed_item_id=_clean_text(row.get("itemId")),
        reviewed_product_name=_clean_text(row.get("itemName")),
        reviewed_variant=_feature_mapping(row.get("features")),
        seller=_clean_text(row.get("sellerName")),
        fulfillment=_clean_text(row.get("fulfilledBy")),
        raw_metadata={
            "status": row.get("status"),
            "review_type": row.get("reviewType"),
            "original_language": row.get("originalLanguage"),
            "original_locale": row.get("originalLocale"),
            "recommended": row.get("recommended"),
            "badge_text": badge_text or None,
        },
    )


def _feature_mapping(value: Any) -> dict[str, str]:
    output: dict[str, str] = {}
    for item in _list(value):
        if not isinstance(item, dict):
            continue
        name = _clean_text(item.get("name") or item.get("displayName") or item.get("key"))
        content = _clean_text(item.get("value") or item.get("displayValue"))
        if name and content and name not in output:
            output[name] = content
    return output


def _flatten_strings(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        return [value]
    if isinstance(value, list):
        return [item for child in value for item in _flatten_strings(child)]
    if isinstance(value, dict):
        return [item for child in value.values() for item in _flatten_strings(child)]
    return []


def _pagination_status(
    *,
    requested_page: int,
    next_page: int | None,
    page_span: str | None,
    aggregate_review_count: int | None,
    page_review_count: int,
) -> str:
    if next_page is not None:
        return WalmartPaginationStatus.VALID if next_page == requested_page + 1 else WalmartPaginationStatus.CHANGED
    span_end = None
    if page_span:
        match = re.fullmatch(r"\s*\d+\s*-\s*(\d+)\s*", page_span)
        span_end = int(match.group(1)) if match else None
    if aggregate_review_count is None:
        return WalmartPaginationStatus.COMPLETE if page_review_count < 10 else WalmartPaginationStatus.MISSING
    if span_end is not None and span_end >= aggregate_review_count:
        return WalmartPaginationStatus.COMPLETE
    if page_review_count == 0 or aggregate_review_count <= requested_page * max(page_review_count, 10):
        return WalmartPaginationStatus.COMPLETE
    return WalmartPaginationStatus.MISSING


def _next_page(pagination: dict[str, Any]) -> int | None:
    next_row = _mapping(pagination.get("next"))
    direct = _page_number(next_row.get("num"))
    if direct is not None:
        return direct
    url = _clean_text(next_row.get("url"))
    if url:
        values = parse_qs(urlsplit("?" + url.lstrip("?")).query).get("page")
        parsed = _page_number(values[0]) if values else None
        if parsed is not None:
            return parsed
    active = _active_page(pagination)
    if active is None:
        return None
    explicit_pages = {
        number
        for row in _list(pagination.get("pages"))
        if isinstance(row, dict)
        for number in (_page_number(row.get("num")),)
        if number is not None
    }
    return active + 1 if active + 1 in explicit_pages else None


def _active_page(pagination: dict[str, Any]) -> int | None:
    for row in _list(pagination.get("pages")):
        if isinstance(row, dict) and row.get("active"):
            return _page_number(row.get("num"))
    return None


def _canonical_walmart_url(value: Any, item_id: str) -> str:
    candidate = _clean_text(value) or f"/ip/{item_id}"
    parts = urlsplit(candidate)
    path = parts.path or f"/ip/{item_id}"
    return urlunsplit(("https", WALMART_HOST, path, "", ""))


def _validate_walmart_review_url(url: str) -> None:
    parts = urlsplit(url)
    if parts.scheme != "https" or parts.hostname != WALMART_HOST:
        raise ValueError("Walmart review URL must use https://www.walmart.com")
    if not re.fullmatch(r"/reviews/product/[0-9]+", parts.path):
        raise ValueError("Walmart review URL has an unsupported path")


def _item_id_from_url(url: str) -> str | None:
    match = re.search(r"/([0-9]+)(?:/)?$", urlsplit(url).path)
    return match.group(1) if match else None


def _looks_like_challenge(text: str) -> bool:
    lowered = text[:20000].casefold()
    if any(marker in lowered for marker in CHALLENGE_MARKERS):
        return True
    return "__next_data__" not in lowered and "captcha" in lowered


def _syndication_source(value: Any) -> str | None:
    if isinstance(value, dict):
        return _clean_text(value.get("name") or value.get("contentLink"))
    return _clean_text(value)


def _listing_fulfillment(reviews: tuple[WalmartReviewObservation, ...]) -> str | None:
    values = {review.fulfillment for review in reviews if review.fulfillment}
    return next(iter(values)) if len(values) == 1 else None


def _availability(value: Any) -> AvailabilityStatus:
    normalized = str(value or "").strip().casefold()
    if normalized in {"in_stock", "instock"}:
        return AvailabilityStatus.IN_STOCK
    if normalized in {"out_of_stock", "outofstock"}:
        return AvailabilityStatus.OUT_OF_STOCK
    if normalized == "preorder":
        return AvailabilityStatus.PREORDER
    return AvailabilityStatus.UNKNOWN


def _date(value: Any) -> date | None:
    text = _clean_text(value)
    if not text:
        return None
    for pattern in ("%m/%d/%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(text, pattern).date()
        except ValueError:
            continue
    return None


def _decimal(value: Any) -> Decimal | None:
    if value is None or value == "":
        return None
    try:
        return Decimal(str(value).replace("$", "").replace(",", ""))
    except InvalidOperation:
        return None


def _integer(value: Any) -> int | None:
    decimal = _decimal(value)
    return int(decimal) if decimal is not None else None


def _page_number(value: Any) -> int | None:
    integer = _integer(value)
    return integer if integer is not None and integer >= 1 else None


def _retry_after_seconds(value: str | None) -> float | None:
    if not value:
        return None
    try:
        return min(60.0, max(1.0, float(value)))
    except ValueError:
        return None


def _identifier_value(
    identifiers: tuple[SkuIdentifierContract, ...], identifier_type: IdentifierType
) -> str | None:
    return next((item.value for item in identifiers if item.identifier_type == identifier_type), None)


def _fixture_payload_text(value: str | dict[str, Any] | list[Any]) -> str:
    return value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)


def _feature_value(value: Any) -> str | None:
    return _clean_text(value)


def _mapping(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def _dig(value: Any, *keys: str) -> Any:
    current = value
    for key in keys:
        if not isinstance(current, dict):
            return None
        current = current.get(key)
    return current


def _clean_text(value: Any) -> str | None:
    if value is None:
        return None
    cleaned = re.sub(r"\s+", " ", str(value)).strip()
    return cleaned or None


def _file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()
