from __future__ import annotations

import re
from decimal import Decimal
from urllib.parse import urlsplit, urlunsplit

from src.models.products import CollectedProduct, NormalizedProduct, ProductSpecification
from src.processing.source_registry import SourceRegistry, default_source_registry


SEEDED_CATEGORIES = (
    "Smoke Alarm",
    "Carbon Monoxide Alarm",
    "Smoke + Carbon Monoxide Combo Alarm",
    "Fire Extinguisher",
    "Fire Escape / Emergency Escape Product",
    "Fire Blanket",
    "Accessory / Adapter",
    "Other Safety Product",
)

_IDENTIFIER_NOISE = re.compile(r"[^A-Z0-9]+")
_SPACE = re.compile(r"\s+")


def normalize_identifier(value: str | None) -> str | None:
    if not value:
        return None
    normalized = _IDENTIFIER_NOISE.sub("-", value.strip().upper()).strip("-")
    return normalized or None


def canonicalize_lowes_url(value: str) -> str:
    parts = urlsplit(value)
    path = re.sub(r"/+", "/", parts.path).rstrip("/") or "/"
    return urlunsplit(("https", "www.lowes.com", path, "", ""))


def canonicalize_kidde_url(value: str) -> str:
    parts = urlsplit(value)
    path = re.sub(r"/+", "/", parts.path).rstrip("/") or "/"
    return urlunsplit(("https", "www.kidde.com", path, "", ""))


def normalize_specification_name(value: str) -> str:
    words = re.findall(r"[a-z0-9]+", value.casefold())
    return "_".join(words)[:300]


def classify_category(title: str, category_text: str | None = None) -> tuple[str | None, Decimal]:
    text = f"{category_text or ''} {title}".casefold()
    smoke = "smoke" in text
    carbon_monoxide = "carbon monoxide" in text or bool(re.search(r"\bco\b", text))
    if (smoke and carbon_monoxide) or any(
        term in text
        for term in ("combination smoke", "smoke and carbon", "smoke & carbon", "smoke/co")
    ):
        return "Smoke + Carbon Monoxide Combo Alarm", Decimal("0.98")
    if "carbon monoxide" in text or re.search(r"\bco detector\b|\bco alarm\b", text):
        return "Carbon Monoxide Alarm", Decimal("0.95")
    if "smoke" in text and any(term in text for term in ("alarm", "detector")):
        return "Smoke Alarm", Decimal("0.95")
    if "fire extinguisher" in text:
        return "Fire Extinguisher", Decimal("0.98")
    if "escape ladder" in text or "emergency escape" in text:
        return "Fire Escape / Emergency Escape Product", Decimal("0.98")
    if "fire blanket" in text:
        return "Fire Blanket", Decimal("0.98")
    if any(
        term in text
        for term in (
            "mounting bracket",
            "adapter plug",
            "alarm adapter",
            "convert adapter",
            "replacement bracket",
        )
    ):
        return "Accessory / Adapter", Decimal("0.90")
    if any(term in text for term in ("safety accessory", "alarm accessory")):
        return "Accessory / Adapter", Decimal("0.85")
    if any(term in text for term in ("key safe", "key security", "key cabinet")):
        return "Other Safety Product", Decimal("0.85")
    return None, Decimal("0")


def normalize_product(
    product: CollectedProduct, *, source_registry: SourceRegistry | None = None
) -> NormalizedProduct:
    registry = source_registry or default_source_registry()
    source_profile = registry.resolve(product.source_name)
    brand = _SPACE.sub(" ", product.brand_name).strip()
    category_name, confidence = classify_category(product.title, product.category_text)
    normalized_model = normalize_identifier(product.model_number or product.retailer_model_id)
    normalized_sku = normalize_identifier(product.manufacturer_sku)

    reasons: list[str] = []
    expected_brand = source_profile.governed_brand_name if source_profile else None
    if expected_brand and brand.casefold() != expected_brand.casefold():
        reasons.append(f"unexpected brand for {product.source_name}: {brand}")
    if category_name is None:
        reasons.append("category could not be mapped to a seeded category")
        category_name = "Other Safety Product"
    if not any((normalized_model, normalized_sku, product.gtin)):
        reasons.append("no confident manufacturer identifier (model, SKU, or GTIN)")
    if product.family_mapping_review_reason:
        reasons.append(product.family_mapping_review_reason)
    if product.product_family_name and (
        product.product_family_confidence is None
        or product.product_family_confidence < Decimal("0.90")
    ):
        reasons.append("product family evidence is below the confirmed mapping threshold")

    specifications = list(product.specifications)
    if product.features:
        specifications.append(
            ProductSpecification(name="Key Features", value=" | ".join(product.features)[:2000])
        )
    specifications = _deduplicate_specifications(specifications)
    data = product.model_dump()
    data.update(
        brand_name=(
            expected_brand
            if expected_brand and brand.casefold() == expected_brand.casefold()
            else brand
        ),
        category_name=category_name,
        canonical_product_name=product.title[:500],
        normalized_model_number=normalized_model,
        normalized_manufacturer_sku=normalized_sku,
        source_name=source_profile.source_name if source_profile else product.source_name,
        canonical_url=(
            source_profile.canonicalize_url(str(product.url))
            if source_profile else str(product.url)
        ),
        mapping_confidence=confidence if normalized_model or normalized_sku or product.gtin else Decimal("0"),
        requires_manual_review=bool(reasons),
        review_reason="; ".join(reasons) or None,
        specifications=specifications,
    )
    return NormalizedProduct.model_validate(data)


def _deduplicate_specifications(specifications: list[ProductSpecification]) -> list[ProductSpecification]:
    result: dict[str, ProductSpecification] = {}
    for specification in specifications:
        key = normalize_specification_name(specification.name)
        if key and key not in result:
            result[key] = specification
    return list(result.values())
