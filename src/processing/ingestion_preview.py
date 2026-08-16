from __future__ import annotations

from collections.abc import Sequence

from src.models.products import NormalizedProduct
from src.processing.deduplication import price_observation_changed, rating_observation_changed
from src.processing.fixture_loader import FixtureRecordRejection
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


def build_batch_ingestion_preview(
    products: Sequence[NormalizedProduct],
    input_records: int,
    rejected_records: Sequence[FixtureRecordRejection],
) -> dict[str, object]:
    """Build a database-free preview using identities observed inside this batch."""
    seen_products: set[tuple[object, ...]] = set()
    seen_skus: set[tuple[object, ...]] = set()
    seen_listings: set[tuple[object, ...]] = set()
    latest_prices: dict[tuple[object, ...], tuple[object, object, str]] = {}
    latest_ratings: dict[tuple[object, ...], tuple[object, object, object]] = {}
    records: list[dict[str, object]] = []
    counts = {
        "products_would_be_created": 0,
        "products_matching_batch_identities": 0,
        "skus_would_be_created": 0,
        "skus_matching_batch_identities": 0,
        "listings_would_be_created": 0,
        "listings_matching_batch_identities": 0,
        "price_observations_would_be_appended": 0,
        "price_observations_would_be_suppressed": 0,
        "rating_observations_would_be_appended": 0,
        "rating_observations_would_be_suppressed": 0,
    }

    for fallback_index, product in enumerate(products, start=1):
        record_index = int(product.raw_metadata.get("fixture_record_index", fallback_index))
        test_only = _is_test_only(product)
        if product.requires_manual_review:
            product_action = sku_action = listing_action = "manual_review"
            price_action = rating_action = "not_processed"
        else:
            product_key = _product_identity(product)
            listing_key = _listing_identity(product)
            sku_key = _sku_identity(product, product_key)
            product_action = _classify_identity(product_key, seen_products)
            listing_action = _classify_identity(listing_key, seen_listings)
            sku_action = _classify_identity(sku_key, seen_skus) if sku_key else "not_present"
            _increment_identity_count(counts, "products", product_action)
            _increment_identity_count(counts, "listings", listing_action)
            if sku_key:
                _increment_identity_count(counts, "skus", sku_action)
            price_action = _price_action(product, listing_key, latest_prices)
            rating_action = _rating_action(product, listing_key, latest_ratings)
            if price_action in {"append", "suppress"}:
                counts[f"price_observations_would_be_{'appended' if price_action == 'append' else 'suppressed'}"] += 1
            if rating_action in {"append", "suppress"}:
                counts[f"rating_observations_would_be_{'appended' if rating_action == 'append' else 'suppressed'}"] += 1

        records.append(
            {
                "record_index": record_index,
                "title": product.title,
                "source_name": product.source_name,
                "source_product_id": product.source_product_id,
                "test_only": test_only,
                "production_eligible": not test_only,
                "manual_review": product.requires_manual_review,
                "review_reason": product.review_reason,
                "product": product_action,
                "sku": sku_action,
                "listing": listing_action,
                "price_observation": price_action,
                "rating_observation": rating_action,
            }
        )

    return {
        "records": records,
        "rejections": [
            {"record_index": item.record_index, "error": item.error}
            for item in rejected_records
        ],
        "summary": {
            "input_records": input_records,
            "valid_records": len(products),
            "rejected_records": len(rejected_records),
            "manual_review_records": sum(item.requires_manual_review for item in products),
            "test_only_records": sum(_is_test_only(item) for item in products),
            **counts,
            "identity_scope": "current input batch only; Azure SQL was not queried",
        },
    }


def _is_test_only(product: NormalizedProduct) -> bool:
    metadata = product.raw_metadata.get("fixture_metadata", {})
    return isinstance(metadata, dict) and metadata.get("test_only") is True


def _product_identity(product: NormalizedProduct) -> tuple[object, ...]:
    if product.gtin:
        return ("gtin", product.gtin)
    if product.normalized_model_number:
        return ("model", product.brand_name.casefold(), product.normalized_model_number)
    if product.normalized_manufacturer_sku:
        return ("manufacturer_sku", product.brand_name.casefold(), product.normalized_manufacturer_sku)
    return ("unresolved", product.canonical_url)


def _sku_identity(
    product: NormalizedProduct, product_key: tuple[object, ...]
) -> tuple[object, ...] | None:
    identifiers = (
        product.normalized_model_number,
        product.normalized_manufacturer_sku,
        product.gtin,
    )
    return (product_key, *identifiers) if any(identifiers) else None


def _listing_identity(product: NormalizedProduct) -> tuple[object, ...]:
    value = product.source_product_id or product.canonical_url
    return (product.source_name.casefold(), value)


def _classify_identity(
    identity: tuple[object, ...], seen: set[tuple[object, ...]]
) -> str:
    if identity in seen:
        return "match_in_batch"
    seen.add(identity)
    return "create_or_match_database"


def _increment_identity_count(counts: dict[str, int], entity: str, action: str) -> None:
    suffix = "matching_batch_identities" if action == "match_in_batch" else "would_be_created"
    counts[f"{entity}_{suffix}"] += 1


def _price_action(product, listing_key, latest) -> str:
    if product.price is None:
        return "not_present"
    previous = latest.get(listing_key)
    current = (product.price, product.original_price, product.currency_code)
    changed = price_observation_changed(previous, *current)
    latest[listing_key] = current
    return "append" if changed else "suppress"


def _rating_action(product, listing_key, latest) -> str:
    if product.rating is None and product.review_count is None:
        return "not_present"
    previous = latest.get(listing_key)
    current = (product.rating, product.rating_scale, product.review_count)
    changed = rating_observation_changed(previous, *current)
    latest[listing_key] = current
    return "append" if changed else "suppress"
