from __future__ import annotations

import json
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from src.models.evidence import RatingEvidenceType
from src.models.reviews import CollectedReview
from src.models.portfolio import GovernedReviewBatchContract
from src.processing.review_batch import ReviewBatchLoadError, load_governed_review_batch
from src.processing.source_registry import default_source_registry


SOURCE_ALIASES = {
    alias.casefold(): profile.source_name
    for profile in default_source_registry().profiles
    for alias in (profile.source_name, *profile.aliases)
}

CATEGORY_ALIASES = {
    "Smoke Alarm": "Smoke Alarm",
    "CO Alarm": "Carbon Monoxide Alarm",
    "Smoke + CO Alarm": "Smoke + Carbon Monoxide Combo Alarm",
}

RATING_EVIDENCE_ALIASES = {
    "observed_fact": RatingEvidenceType.SOURCE_OBSERVED,
    "source_observed": RatingEvidenceType.SOURCE_OBSERVED,
    "calculated_metric": RatingEvidenceType.CALCULATED,
    "calculated": RatingEvidenceType.CALCULATED,
    "missing": RatingEvidenceType.MISSING,
}


class ReviewEvidenceLoadError(ValueError):
    pass


@dataclass(frozen=True)
class ReviewRecordRejection:
    record_index: int
    error: str


@dataclass(frozen=True)
class ReviewEvidenceLoadResult:
    input_records: int
    reviews: list[CollectedReview]
    rejected_records: list[ReviewRecordRejection]
    documented_duplicates_excluded: int
    documented_cross_variant_excluded: int
    batch_key: str = "preliminary_findings_2026-08-22"
    collection_method: str = "legacy_import"
    governed_batch: GovernedReviewBatchContract | None = None


def load_review_evidence(path: Path) -> ReviewEvidenceLoadResult:
    try:
        raw_payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ReviewEvidenceLoadError(f"Could not read review evidence {path}: {exc}") from exc
    if isinstance(raw_payload, dict) and raw_payload.get("schema_version") == "2.0.0" and "reviews" in raw_payload:
        try:
            loaded = load_governed_review_batch(path)
        except ReviewBatchLoadError as exc:
            raise ReviewEvidenceLoadError(str(exc)) from exc
        return ReviewEvidenceLoadResult(
            input_records=len(loaded.batch.reviews),
            reviews=loaded.reviews,
            rejected_records=[],
            documented_duplicates_excluded=0,
            documented_cross_variant_excluded=0,
            batch_key=loaded.batch.batch_key,
            collection_method=loaded.batch.collection_method,
            governed_batch=loaded.batch,
        )
    payload = raw_payload
    if not isinstance(payload, dict):
        raise ReviewEvidenceLoadError("Review evidence export must be a JSON object")
    review_rows = payload.get("review_evidence")
    product_rows = payload.get("product_comparison_table")
    if not isinstance(review_rows, list) or not isinstance(product_rows, list):
        raise ReviewEvidenceLoadError(
            "Review evidence export requires review_evidence and product_comparison_table arrays"
        )
    products = {
        (str(row.get("brand", "")).strip(), str(row.get("model_sku", "")).strip()): row
        for row in product_rows
        if isinstance(row, dict)
    }
    reviews: list[CollectedReview] = []
    rejections: list[ReviewRecordRejection] = []
    for index, row in enumerate(review_rows, start=1):
        try:
            if not isinstance(row, dict):
                raise ValueError("review record must be an object")
            product = products.get(
                (str(row.get("brand", "")).strip(), str(row.get("model_sku", "")).strip())
            )
            if product is None:
                raise ValueError("review does not match one reviewed panel product")
            reviews.append(_to_collected_review(row, product))
        except (ValidationError, ValueError, TypeError) as exc:
            rejections.append(ReviewRecordRejection(index, str(exc)))
    coverage = payload.get("dataset_coverage")
    coverage = coverage if isinstance(coverage, dict) else {}
    return ReviewEvidenceLoadResult(
        input_records=len(review_rows),
        reviews=reviews,
        rejected_records=rejections,
        documented_duplicates_excluded=int(coverage.get("duplicates_excluded", 0)),
        documented_cross_variant_excluded=int(
            coverage.get("cross_variant_reviews_excluded", 0)
        ),
    )


def build_review_evidence_preview(
    loaded: ReviewEvidenceLoadResult, *, write_requested: bool, environment_writes_enabled: bool
) -> dict[str, Any]:
    fingerprints = Counter(review.review_fingerprint.hex() for review in loaded.reviews)
    duplicate_records = sum(count - 1 for count in fingerprints.values() if count > 1)
    rating_types = Counter(review.rating_evidence_type.value for review in loaded.reviews)
    source_counts = Counter(review.source_name for review in loaded.reviews)
    sku_counts = Counter(
        f"{review.brand_name} | {review.model_sku}" for review in loaded.reviews
    )
    if loaded.governed_batch is not None:
        mapping_statuses = Counter(
            item.mapping_status.value for item in loaded.governed_batch.reviews
        )
        exact_identity = mapping_statuses["exact"]
        ambiguous_identity = mapping_statuses["pooled_variant_ambiguous"]
        candidate_identity = mapping_statuses["candidate"]
        rejected_cross_variant_identity = mapping_statuses["rejected_cross_variant"]
    else:
        exact_identity = sum(bool(review.identity_tokens) for review in loaded.reviews)
        ambiguous_identity = len(loaded.reviews) - exact_identity
        candidate_identity = 0
        rejected_cross_variant_identity = 0
    writes_enabled = write_requested and environment_writes_enabled
    return {
        "mode": "azure_write" if write_requested else "dry_run",
        "reviews_discovered": loaded.input_records,
        "reviews_valid": len(loaded.reviews),
        "exact_mappings": exact_identity,
        "ambiguous_mappings": ambiguous_identity,
        "candidate_mappings": candidate_identity,
        "rejected_cross_variant_mappings": rejected_cross_variant_identity,
        "rejected_records": len(loaded.rejected_records),
        "rejections": [
            {"record_index": item.record_index, "error": item.error}
            for item in loaded.rejected_records
        ],
        "duplicates_that_would_be_reused": duplicate_records,
        "documented_duplicates_already_excluded": loaded.documented_duplicates_excluded,
        "documented_cross_variant_reviews_already_excluded": (
            loaded.documented_cross_variant_excluded
        ),
        "ratings": dict(sorted(rating_types.items())),
        "sources": dict(sorted(source_counts.items())),
        "products_skus_represented": dict(sorted(sku_counts.items())),
        "product_sku_count": len(sku_counts),
        "database_identity_checked": False,
        "database_duplicates_checked": False,
        "mapping_basis": (
            "governed canonical SKU and source-scoped identifier aliases"
            if loaded.governed_batch is not None
            else "legacy reviewed panel product/model/SKU identity"
        ),
        "safety": {
            "write_requested": write_requested,
            "environment_writes_enabled": environment_writes_enabled,
            "writes_enabled": writes_enabled,
            "azure_would_be_contacted": writes_enabled and bool(loaded.reviews),
            "azure_contacted_during_preview": False,
        },
    }


def _to_collected_review(
    row: dict[str, Any], product: dict[str, Any]
) -> CollectedReview:
    raw_source = str(row.get("source", "")).strip().casefold()
    canonical_source = SOURCE_ALIASES.get(raw_source)
    if canonical_source is None:
        raise ValueError(f"review source is not governed for ingestion: {raw_source!r}")
    rating = row.get("rating")
    raw_rating_type = str(row.get("rating_evidence_type", "")).strip()
    rating_type = (
        RatingEvidenceType.MISSING
        if rating is None
        else RATING_EVIDENCE_ALIASES.get(raw_rating_type)
    )
    if rating_type is None:
        raise ValueError(f"unsupported rating evidence type: {raw_rating_type!r}")
    source_url = str(row.get("source_url") or product.get("product_url") or "").strip()
    category = CATEGORY_ALIASES.get(str(row.get("category", "")).strip())
    if category is None:
        raise ValueError(f"review category is not governed: {row.get('category')!r}")
    raw_metadata = {
        "evidence_origin": "preliminary_findings_2026-08-22",
        "dataset_review_id": row.get("review_id"),
        "original_source": raw_source,
        "retailer": row.get("retailer"),
        "sample_rank": row.get("sample_rank"),
        "panel_pair_id": product.get("pair_id"),
        "panel_product_url": product.get("product_url"),
        "original_category": row.get("category"),
        "original_rating_evidence_type": raw_rating_type,
        "rating_basis": row.get("rating_basis"),
        "source_evidence_type": row.get("evidence_type"),
        "themes": row.get("themes", []),
        "sentiment_bucket": row.get("sentiment_bucket"),
    }
    return CollectedReview.model_validate(
        {
            "source_name": raw_source,
            "canonical_source_name": canonical_source,
            "retailer_name": row.get("retailer"),
            "brand_name": row.get("brand"),
            "category_name": category,
            "product_name": product.get("product_name"),
            "model_sku": row.get("model_sku"),
            "listing_url": source_url,
            "external_review_id": row.get("external_review_id"),
            "review_url": source_url,
            "reviewer_display_name": row.get("author") or None,
            "review_title": row.get("title") or None,
            "review_text": row.get("review_text"),
            "star_rating": rating,
            "rating_scale": 5,
            "rating_evidence_type": rating_type,
            "rating_evidence_notes": row.get("rating_basis"),
            "review_date": row.get("review_date"),
            "collected_at": row.get("capture_timestamp"),
            "is_incentivized": row.get("incentivized"),
            "is_verified_purchase": row.get("verified"),
            "raw_metadata": raw_metadata,
        }
    )
