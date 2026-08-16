from __future__ import annotations

from src.models.products import NormalizedProduct
from src.processing.normalization import normalize_specification_name


def build_ingestion_preview(product: NormalizedProduct) -> dict[str, object]:
    """Describe the existing repository writes without connecting to Azure SQL."""
    return {
        "resolved_brand": {
            "natural_key": product.brand_name,
            "expected_existing_seed": "First Alert",
        },
        "resolved_source": {
            "natural_key": product.source_name,
            "expected_existing_seed": "Lowe's",
        },
        "canonical_product": {
            "product_name": product.canonical_product_name,
            "category_name": product.category_name,
            "model_number": product.normalized_model_number,
            "description": product.description,
            "product_url": product.canonical_url,
            "image_url": str(product.image_url) if product.image_url else None,
        },
        "sku_model": {
            "model_number": product.normalized_model_number,
            "manufacturer_sku": product.normalized_manufacturer_sku,
            "gtin": product.gtin,
            "mapping_confidence": str(product.mapping_confidence),
        },
        "listing": {
            "source_product_id": product.source_product_id,
            "retailer_item_id": product.retailer_item_id,
            "retailer_model_id": product.retailer_model_id,
            "listing_url": product.canonical_url,
            "listing_title": product.title,
            "availability_status": product.availability_status.value,
            "observed_at": product.collected_at.isoformat(),
        },
        "price_observation": (
            {
                "price": str(product.price),
                "original_price": str(product.original_price) if product.original_price is not None else None,
                "currency_code": product.currency_code,
                "append_only_if_changed": True,
            }
            if product.price is not None
            else None
        ),
        "rating_review_observation": (
            {
                "rating": str(product.rating) if product.rating is not None else None,
                "rating_scale": str(product.rating_scale),
                "review_count": product.review_count,
                "append_only_if_changed": True,
            }
            if product.rating is not None or product.review_count is not None
            else None
        ),
        "specifications": [
            {
                "specification_name": normalize_specification_name(specification.name),
                "display_name": specification.name,
                "value": specification.value,
                "numeric_value": (
                    str(specification.numeric_value)
                    if specification.numeric_value is not None
                    else None
                ),
                "unit": specification.unit,
                "append_only_if_changed": True,
            }
            for specification in product.specifications
        ],
        "manual_review": {
            "required": product.requires_manual_review,
            "reason": product.review_reason,
        },
    }
