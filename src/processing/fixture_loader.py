from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from src.models.products import CollectedProduct, ProductSpecification


class FixtureLoadError(ValueError):
    """The local fixture could not be parsed into a collected product."""


class ProductFixture(BaseModel):
    """Human-friendly local representation of collector-equivalent facts."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    title: str
    product_url: str
    brand: str
    model_number: str | None = None
    manufacturer_sku: str | None = None
    gtin: str | None = None
    lowes_item_id: str | None = None
    lowes_model_id: str | None = None
    category: str | None = None
    price: Any | None = None
    original_price: Any | None = None
    currency_code: str = "USD"
    rating: Any | None = None
    review_count: int | None = None
    availability: str = "unknown"
    image_url: str | None = None
    description: str | None = None
    specifications: dict[str, Any] | list[dict[str, Any]] = Field(default_factory=dict)
    features: list[str] = Field(default_factory=list)
    collected_timestamp: str

    def to_collected_product(self) -> CollectedProduct:
        specifications = _convert_specifications(self.specifications)
        return CollectedProduct.model_validate(
            {
                "source_name": "Lowe's",
                "brand_name": self.brand,
                "title": self.title,
                "url": self.product_url,
                "source_product_id": self.lowes_item_id,
                "retailer_item_id": self.lowes_item_id,
                "retailer_model_id": self.lowes_model_id,
                "model_number": self.model_number or self.lowes_model_id,
                "manufacturer_sku": self.manufacturer_sku,
                "gtin": self.gtin,
                "category_text": self.category,
                "description": self.description,
                "price": self.price,
                "original_price": self.original_price,
                "currency_code": self.currency_code,
                "rating": self.rating,
                "review_count": self.review_count,
                "availability_status": self.availability,
                "image_url": self.image_url,
                "specifications": specifications,
                "features": self.features,
                "collected_at": self.collected_timestamp,
                "raw_metadata": {"fixture_import": True},
            }
        )


def load_product_fixture(path: Path) -> list[CollectedProduct]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise FixtureLoadError(f"Could not read fixture {path}: {exc}") from exc
    records = payload if isinstance(payload, list) else [payload]
    if not records or not all(isinstance(record, dict) for record in records):
        raise FixtureLoadError("Fixture must contain one product object or a non-empty list of objects")
    try:
        return [ProductFixture.model_validate(record).to_collected_product() for record in records]
    except (ValidationError, ValueError, TypeError) as exc:
        raise FixtureLoadError(f"Fixture validation failed: {exc}") from exc


def _convert_specifications(
    values: dict[str, Any] | list[dict[str, Any]],
) -> list[ProductSpecification]:
    if isinstance(values, dict):
        return [ProductSpecification(name=name, value=str(value)) for name, value in values.items()]
    return [ProductSpecification.model_validate(value) for value in values]
