from __future__ import annotations

import hashlib
import json
from abc import ABC, abstractmethod
from datetime import datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, HttpUrl, computed_field, field_validator, model_validator

from src.models.portfolio import IdentifierType, SkuIdentifierContract
from src.models.products import CollectedProduct


class CollectionMethod(StrEnum):
    DETERMINISTIC_API = "deterministic_api"
    DETERMINISTIC_HTTP = "deterministic_http"
    BROWSER_REQUIRED = "browser_required"
    HUMAN_ASSISTED = "human_assisted"


class EvidenceEntityType(StrEnum):
    CATALOG_PAGE = "catalog_page"
    PRODUCT_PAGE = "product_page"
    LISTING_PAGE = "listing_page"
    REVIEW_PAGE = "review_page"
    API_RESPONSE = "api_response"
    HUMAN_IMPORT = "human_import"


class AdapterCapabilities(BaseModel):
    model_config = ConfigDict(extra="forbid")

    manufacturer_catalog_discovery: bool = False
    pagination: bool = False
    product_parsing: bool = True
    identifier_extraction: bool = True
    listing_discovery: bool = False
    review_discovery: bool = False
    checkpoints: bool = True
    raw_evidence_fixtures: bool = True


class SourceAdapterConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    adapter_key: str = Field(min_length=1, max_length=200)
    source_name: str = Field(min_length=1, max_length=300)
    market_code: str = Field(default="GLOBAL", min_length=2, max_length=20)
    manufacturer_brand_name: str | None = Field(default=None, max_length=200)
    collection_method: CollectionMethod
    capabilities: AdapterCapabilities = Field(default_factory=AdapterCapabilities)
    page_size: int = Field(default=100, ge=1, le=1000)
    metadata: dict[str, Any] = Field(default_factory=dict)

    @field_validator("market_code")
    @classmethod
    def normalize_market(cls, value: str) -> str:
        return value.upper()


class DiscoveryReference(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    entity_key: str = Field(min_length=1, max_length=500)
    source_item_id: str | None = Field(default=None, max_length=500)
    url: HttpUrl | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class DiscoveryPage(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    items: list[DiscoveryReference]
    next_cursor: str | None = Field(default=None, max_length=2000)
    is_complete: bool

    @model_validator(mode="after")
    def validate_cursor(self) -> "DiscoveryPage":
        if not self.is_complete and not self.next_cursor:
            raise ValueError("incomplete discovery pages require next_cursor")
        if self.is_complete and self.next_cursor:
            raise ValueError("complete discovery pages cannot expose next_cursor")
        return self


class RawEvidenceFixture(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, frozen=True)

    fixture_key: str = Field(min_length=1, max_length=300)
    source_name: str = Field(min_length=1, max_length=300)
    entity_type: EvidenceEntityType
    collection_method: CollectionMethod
    captured_at: datetime
    source_url: HttpUrl | None = None
    content_type: str = Field(min_length=1, max_length=200)
    payload: str | dict[str, Any] | list[Any]
    metadata: dict[str, Any] = Field(default_factory=dict)

    @computed_field
    @property
    def content_sha256(self) -> str:
        material = json.dumps(
            self.payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False
        )
        return hashlib.sha256(material.encode("utf-8")).hexdigest()


class SourceAdapter(ABC):
    """Source-neutral contract. Implementations remain fixture-testable and write-free."""

    config: SourceAdapterConfig

    def __init__(self, config: SourceAdapterConfig) -> None:
        self.config = config

    @abstractmethod
    def discover_catalog_page(self, cursor: str | None = None) -> DiscoveryPage:
        """Return one deterministic catalog page and an opaque resume cursor."""

    @abstractmethod
    def parse_product(self, evidence: RawEvidenceFixture) -> CollectedProduct:
        """Parse one retained evidence fixture without performing source I/O."""

    def extract_identifiers(
        self, product: CollectedProduct
    ) -> tuple[SkuIdentifierContract, ...]:
        candidates = (
            (IdentifierType.MANUFACTURER_MODEL, product.model_number, None),
            (IdentifierType.MPN, product.manufacturer_sku, None),
            (IdentifierType.GTIN, product.gtin, None),
            (IdentifierType.RETAILER_ITEM_ID, product.retailer_item_id, self.config.source_name),
            (IdentifierType.SOURCE_MODEL_ALIAS, product.retailer_model_id, self.config.source_name),
        )
        output: list[SkuIdentifierContract] = []
        seen: set[tuple[str, str, str, str]] = set()
        for identifier_type, value, source_name in candidates:
            if not value:
                continue
            identifier = SkuIdentifierContract(
                identifier_type=identifier_type,
                value=value,
                source_name=source_name,
                market_code=self.config.market_code,
                is_primary=not output,
            )
            if identifier.lookup_key not in seen:
                seen.add(identifier.lookup_key)
                output.append(identifier)
        return tuple(output)

    def discover_listing_page(
        self, product: CollectedProduct, cursor: str | None = None
    ) -> DiscoveryPage:
        if not self.config.capabilities.listing_discovery:
            return DiscoveryPage(items=[], is_complete=True)
        raise NotImplementedError("adapter declares listing discovery but does not implement it")

    def discover_review_page(
        self, listing: DiscoveryReference, cursor: str | None = None
    ) -> DiscoveryPage:
        if not self.config.capabilities.review_discovery:
            return DiscoveryPage(items=[], is_complete=True)
        raise NotImplementedError("adapter declares review discovery but does not implement it")
