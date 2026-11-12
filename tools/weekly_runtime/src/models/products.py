from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, HttpUrl, field_validator, model_validator


class AvailabilityStatus(StrEnum):
    IN_STOCK = "in_stock"
    OUT_OF_STOCK = "out_of_stock"
    LIMITED = "limited"
    PREORDER = "preorder"
    DISCONTINUED = "discontinued"
    UNKNOWN = "unknown"


class ProductLifecycleStatus(StrEnum):
    CURRENT = "current"
    DISCONTINUED = "discontinued"
    UNKNOWN = "unknown"


class ProductSpecification(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    name: str = Field(min_length=1, max_length=300)
    value: str = Field(min_length=1, max_length=2000)
    numeric_value: Decimal | None = None
    unit: str | None = Field(default=None, max_length=100)


class CollectedProduct(BaseModel):
    """Source-shaped facts. No canonical identity decisions are made here."""

    model_config = ConfigDict(str_strip_whitespace=True)

    source_name: str = Field(min_length=1, max_length=300)
    brand_name: str
    title: str = Field(min_length=1, max_length=1000)
    url: HttpUrl
    source_product_id: str | None = Field(default=None, max_length=300)
    retailer_item_id: str | None = Field(default=None, max_length=300)
    retailer_model_id: str | None = Field(default=None, max_length=300)
    model_number: str | None = Field(default=None, max_length=300)
    manufacturer_sku: str | None = Field(default=None, max_length=300)
    gtin: str | None = None
    category_text: str | None = None
    description: str | None = None
    price: Decimal | None = None
    original_price: Decimal | None = None
    currency_code: str = "USD"
    rating: Decimal | None = None
    rating_scale: Decimal = Decimal("5")
    review_count: int | None = None
    availability_status: AvailabilityStatus = AvailabilityStatus.UNKNOWN
    lifecycle_status: ProductLifecycleStatus = ProductLifecycleStatus.UNKNOWN
    image_url: HttpUrl | None = None
    specifications: list[ProductSpecification] = Field(default_factory=list)
    features: list[str] = Field(default_factory=list)
    product_family_name: str | None = Field(default=None, max_length=300)
    product_family_confidence: Decimal | None = None
    product_family_evidence: str | None = Field(default=None, max_length=2000)
    family_mapping_review_reason: str | None = Field(default=None, max_length=2000)
    collected_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    raw_metadata: dict[str, Any] = Field(default_factory=dict)

    @field_validator("gtin")
    @classmethod
    def validate_gtin(cls, value: str | None) -> str | None:
        if value is None:
            return None
        digits = "".join(character for character in value if character.isdigit())
        return digits if len(digits) in {8, 12, 13, 14} else None

    @field_validator("currency_code")
    @classmethod
    def uppercase_currency(cls, value: str) -> str:
        value = value.upper()
        if len(value) != 3 or not value.isalpha():
            raise ValueError("currency_code must be a three-letter ISO-style code")
        return value

    @model_validator(mode="after")
    def validate_observations(self) -> "CollectedProduct":
        if self.price is not None and self.price < 0:
            raise ValueError("price cannot be negative")
        if self.original_price is not None and self.original_price < 0:
            raise ValueError("original_price cannot be negative")
        if self.rating_scale <= 0:
            raise ValueError("rating_scale must be positive")
        if self.rating is not None and self.rating > self.rating_scale:
            raise ValueError("rating cannot exceed rating_scale")
        if self.rating is not None and self.rating < 0:
            raise ValueError("rating cannot be negative")
        if self.review_count is not None and self.review_count < 0:
            raise ValueError("review_count cannot be negative")
        if self.product_family_confidence is not None and not (
            Decimal("0") <= self.product_family_confidence <= Decimal("1")
        ):
            raise ValueError("product_family_confidence must be between 0 and 1")
        return self


class NormalizedProduct(CollectedProduct):
    """Validated source facts plus stable canonical normalization decisions."""

    category_name: str
    canonical_product_name: str = Field(max_length=500)
    normalized_model_number: str | None = None
    normalized_manufacturer_sku: str | None = None
    canonical_url: str
    mapping_confidence: Decimal = Decimal("0")
    requires_manual_review: bool = False
    review_reason: str | None = None
