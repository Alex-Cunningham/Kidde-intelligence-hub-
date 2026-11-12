from __future__ import annotations

from dataclasses import dataclass

from src.models.products import CollectedProduct
from src.processing.normalization import normalize_identifier


@dataclass(frozen=True)
class ProductSelectionPolicy:
    """Configuration-driven product acceptance; empty sets mean unrestricted."""

    allowed_brand_names: frozenset[str] = frozenset()
    allowed_model_identifiers: frozenset[str] = frozenset()
    governed_brand_name: str | None = None

    @classmethod
    def for_brand(cls, brand_name: str) -> "ProductSelectionPolicy":
        cleaned = brand_name.strip()
        return cls(
            allowed_brand_names=frozenset({cleaned.casefold()}),
            governed_brand_name=cleaned,
        )

    @classmethod
    def from_values(
        cls,
        *,
        allowed_brand_names: tuple[str, ...] = (),
        allowed_model_identifiers: tuple[str, ...] = (),
    ) -> "ProductSelectionPolicy":
        cleaned_brands = tuple(value.strip() for value in allowed_brand_names if value.strip())
        return cls(
            allowed_brand_names=frozenset(
                value.casefold() for value in cleaned_brands
            ),
            allowed_model_identifiers=frozenset(
                normalized
                for value in allowed_model_identifiers
                if (normalized := normalize_identifier(value)) is not None
            ),
            governed_brand_name=cleaned_brands[0] if len(cleaned_brands) == 1 else None,
        )

    @property
    def single_brand_name(self) -> str | None:
        return self.governed_brand_name if len(self.allowed_brand_names) == 1 else None

    def accepts(self, product: CollectedProduct) -> bool:
        if (
            self.allowed_brand_names
            and product.brand_name.strip().casefold() not in self.allowed_brand_names
        ):
            return False
        if self.allowed_model_identifiers:
            identifiers = {
                value
                for candidate in (
                    product.model_number,
                    product.manufacturer_sku,
                    product.retailer_model_id,
                    product.retailer_item_id,
                    product.gtin,
                )
                if (value := normalize_identifier(candidate)) is not None
            }
            if not identifiers.intersection(self.allowed_model_identifiers):
                return False
        return True

    def rejection_reason(self, product: CollectedProduct) -> str | None:
        if self.accepts(product):
            return None
        if (
            self.allowed_brand_names
            and product.brand_name.strip().casefold() not in self.allowed_brand_names
        ):
            return f"brand {product.brand_name!r} is outside the configured brand scope"
        return "product identifiers are outside the configured model scope"
