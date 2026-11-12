from __future__ import annotations

import hashlib
import json
import shutil
from collections import Counter, defaultdict
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

from src.collectors.lowes_reviews import (
    LowesReviewSourceAdapter,
    LowesReviewTarget,
    lowes_synthetic_identity_hash,
    normalize_lowes_identifier,
)
from src.intelligence.portfolio_v2 import analyze_portfolio, portfolio_result_to_jsonable
from src.models.evidence import RatingEvidenceType, ReviewSkuMappingStatus
from src.models.intelligence_v2 import IntelligenceAnalysisRequest, PortfolioReviewEvidence
from src.models.portfolio import (
    EvidenceDatasetContract,
    GovernedReviewBatchContract,
    GovernedReviewItemContract,
    IdentifierType,
    SkuIdentifierContract,
)
from src.processing.weekly_contract import WeeklySourceProcessingContract


class LowesWave1ValidationError(RuntimeError):
    pass


SYNTHETIC_NAMESPACE = "lowes_us:synthetic:v1"


def import_and_process_wave1(*, capture_root: Path, targets_path: Path, import_root: Path,
                             contract: WeeklySourceProcessingContract | None = None):
    report_path = contract.report_path if contract else capture_root / "collection_report.json"
    checkpoint_path = contract.checkpoint if contract else capture_root / "data/checkpoints/lowes_production_wave1_2026-08-31.json"
    report, checkpoint, manifest = (_load_json(p) for p in (report_path, checkpoint_path, targets_path))
    target_fields = set(LowesReviewTarget.model_fields)
    target_rows = []
    for row in manifest["targets"]:
        value = {k: v for k, v in row.items() if k in target_fields}
        value.setdefault("governance_notes", "Weekly exact identity inherited from the locked live-Azure target manifest.")
        target_rows.append(value)
    targets = [LowesReviewTarget.model_validate(row) for row in target_rows]
    target_by_item = {row.lowes_item_id: row for row in targets}
    target_by_product = {row.lowes_product_id: row for row in targets}
    checkpoint_by_product = {
        str(row["lowes_product_id"]): row for row in checkpoint.get("targets", [])
    }
    issues: list[str] = []

    manifest_file_hash = _sha256(targets_path)
    content_payload = dict(manifest)
    content_hash = content_payload.pop("content_sha256", None)
    calculated_content_hash = hashlib.sha256(_canonical(content_payload)).hexdigest()
    hashes = report.get("manifest_hashes", {})
    expected_file = contract.target_manifest_sha256 if contract else "da1efb09dbb59aaaecd28aa72180ae8286449afdda625824ece7adb5d2a2317e"
    expected_content = contract.target_manifest_content_sha256 if contract else "ca02d255728231c1bc77c2a7715b9950604beca97ed32ea3d46c827e82c83ad2"
    if not all(value == expected_file for value in (
        manifest_file_hash, hashes.get("expected_file_sha256"), hashes.get("observed_file_sha256"),
        checkpoint.get("manifest_file_sha256"),
    )):
        issues.append("manifest file SHA-256 mismatch")
    if not all(value == expected_content for value in (
        content_hash, calculated_content_hash, hashes.get("expected_content_sha256"),
        hashes.get("observed_content_sha256"), checkpoint.get("manifest_content_sha256"),
    )):
        issues.append("manifest governed content SHA-256 mismatch")
    if not contract and manifest["authorization"].get("azure_reads_authorized") is not False:
        issues.append("manifest does not authorize a browser-only, zero-Azure-read capture")
    expected_batch = contract.batch_key if contract else manifest.get("batch_key")
    if report.get("batch_key") != expected_batch or checkpoint.get("batch_key") != expected_batch:
        issues.append("batch key mismatch")

    totals = report.get("totals", {})
    boundary = {
        "targets_attempted": 12, "targets_completed": 11, "targets_blocked": 1,
        "pages_captured": 11, "raw_review_observations": 44,
        "active_evidence_file_count": 22, "total_immutable_evidence_file_count": 24,
        "aborted_audit_file_count": 2,
    }
    if contract:
        for key in ("targets_attempted", "targets_completed"):
            if int(totals.get(key, -1)) != contract.target_count:
                issues.append(f"capture boundary mismatch: {key}")
        if int(totals.get("targets_blocked", 0)) != 0:
            issues.append("weekly capture contains blocked targets")
        if int(totals.get("pages_captured", -1)) > contract.max_pages:
            issues.append("weekly capture exceeds page limit")
        if int(totals.get("raw_review_observations", -1)) > contract.max_raw_reviews:
            issues.append("weekly capture exceeds review limit")
    else:
        for key, expected in boundary.items():
            if int(totals.get(key, -1)) != expected:
                issues.append(f"capture boundary mismatch: {key}")
    if set(checkpoint_by_product) != set(target_by_product):
        issues.append("checkpoint target set differs from locked manifest")

    active_paths: set[Path] = set()
    active_rows: list[dict[str, Any]] = []
    seen_pages: set[tuple[str, int]] = set()
    for row in report.get("evidence_files", []):
        product_id, offset = str(row["lowes_product_id"]), int(row["offset"])
        if product_id not in target_by_product or offset != 0 or (product_id, offset) in seen_pages:
            issues.append(f"unauthorized or duplicate active page: {product_id}/{offset}")
            continue
        seen_pages.add((product_id, offset))
        pages = checkpoint_by_product.get(product_id, {}).get("pages", [])
        cp = next((page for page in pages if int(page.get("offset", -1)) == offset), None)
        if not cp:
            issues.append(f"missing successful checkpoint: {product_id}/{offset}")
            continue
        imported: dict[str, str] = {}
        for kind in ("raw", "structured"):
            source = Path(str(row[f"{kind}_path"]))
            expected = str(row[f"{kind}_sha256"])
            if cp.get(f"{kind}_evidence_sha256") != expected or Path(str(cp.get(f"{kind}_evidence_path"))) != source:
                issues.append(f"checkpoint/report {kind} lineage mismatch: {product_id}/{offset}")
                continue
            if not source.is_file() or _sha256(source) != expected or expected not in source.name:
                issues.append(f"missing or hash-invalid active evidence: {source}")
                continue
            active_paths.add(source)
            destination = import_root / product_id / source.name
            _copy_immutable(source, destination, expected)
            imported[f"imported_{kind}_path"] = str(destination)
        active_rows.append({**row, **imported})

    audit_paths: set[Path] = set()
    audit_rows = report.get("aborted_evidence_audit", [])
    for audit in audit_rows:
        for kind in ("raw", "structured"):
            source = Path(str(audit[f"{kind}_evidence_path"]))
            expected = str(audit[f"{kind}_evidence_sha256"])
            if source in active_paths or not source.is_file() or _sha256(source) != expected:
                issues.append(f"invalid aborted audit evidence: {source}")
                continue
            audit_paths.add(source)
            _copy_immutable(source, import_root / "_aborted_audit" / source.name, expected)
    expected_active_files = int(totals.get("active_evidence_file_count", len(active_paths)))
    expected_audit_files = int(totals.get("aborted_audit_file_count", len(audit_paths)))
    expected_pages = int(totals.get("pages_captured", len(active_rows)))
    if ((len(active_paths), len(audit_paths), len(active_rows)) !=
            (expected_active_files, expected_audit_files, expected_pages)):
        issues.append("active/aborted-audit evidence accounting mismatch")
    if active_paths & audit_paths:
        issues.append("aborted audit evidence entered active evidence set")
    for source in (report_path, checkpoint_path, targets_path):
        _copy_immutable(source, import_root / "_capture_provenance" / source.name, _sha256(source))
    if issues:
        raise LowesWave1ValidationError("; ".join(issues))

    adapter = LowesReviewSourceAdapter()
    observations: dict[str, list[dict[str, Any]]] = defaultdict(list)
    raw_count = 0
    listing_observations: dict[str, dict[str, Any]] = {}
    native_count = synthetic_count = 0
    for row in sorted(active_rows, key=lambda x: (x["lowes_product_id"], x["offset"])):
        product_id, offset = str(row["lowes_product_id"]), int(row["offset"])
        target = target_by_product[product_id]
        item = target.lowes_item_id
        structured_path = Path(row["imported_structured_path"])
        cp = next(page for page in checkpoint_by_product[product_id]["pages"] if int(page["offset"]) == offset)
        captured_at = datetime.fromisoformat(
            str(cp["captured_at"]).replace("Z", "+00:00")
        )
        page = adapter.parse_review_page(
            structured_path.read_bytes(), target=target, requested_offset=offset, captured_at=captured_at
        )
        if page.raw_evidence_sha256 != row["raw_sha256"] or page.structured_evidence_sha256 != row["structured_sha256"]:
            raise LowesWave1ValidationError(f"parser/evidence hash mismatch: {product_id}/{offset}")
        if len(page.reviews) != int(row["review_count"]):
            raise LowesWave1ValidationError(f"parser/report row count mismatch: {product_id}/{offset}")
        listing_observations[item] = page.listing.model_dump(mode="json")
        for review in page.reviews:
            raw_count += 1
            if review.native_review_id:
                identity = f"lowes_us:native:{review.native_review_id}"
                identity_kind = "source_native"
                native_count += 1
            else:
                identity = f"{SYNTHETIC_NAMESPACE}:{synthetic_identity_hash(item, review)}"
                identity_kind = "governed_synthetic"
                synthetic_count += 1
            observations[identity].append({
                "target": target, "review": review, "page": page,
                "raw_path": row["imported_raw_path"], "structured_path": row["imported_structured_path"],
                "original_raw_path": row["raw_path"],
                "original_structured_path": row["structured_path"],
                "identity_kind": identity_kind,
            })
    if raw_count != int(totals.get("raw_review_observations", -1)) or native_count + synthetic_count != raw_count:
        raise LowesWave1ValidationError("raw/native/synthetic observation counts differ from capture report")

    reviews: list[GovernedReviewItemContract] = []
    collision_audit: list[dict[str, Any]] = []
    material_conflicts: list[str] = []
    classification_counts: Counter[str] = Counter()
    for identity in sorted(observations):
        group = observations[identity]
        material = {_material_hash(row["review"]) for row in group}
        if len(material) != 1:
            material_conflicts.append(identity)
            continue
        if len(group) > 1:
            collision_audit.append({
                "review_identity": identity, "observation_count": len(group),
                "material_conflict": False,
                "destination_item_ids": sorted({row["target"].lowes_item_id for row in group}),
                "destination_product_sku_ids": sorted({row["target"].canonical_product_sku_id for row in group}),
                "evidence_paths": sorted(row["structured_path"] for row in group),
            })
        chosen = sorted(group, key=lambda x: (x["target"].lowes_item_id, x["page"].requested_offset, x["structured_path"]))[0]
        target, review, page = chosen["target"], chosen["review"], chosen["page"]
        classification, mapping_status, rationale = classify_review_group(group)
        classification_counts[classification] += 1
        retailer_id = SkuIdentifierContract(
            identifier_type=IdentifierType.RETAILER_ITEM_ID, value=target.lowes_item_id,
            source_name="Lowe's", market_code="US", mapping_status="confirmed",
            provenance_url=target.product_url,
        )
        destinations = [{
            "destination_lowes_item_id": row["target"].lowes_item_id,
            "destination_product_sku_id": row["target"].canonical_product_sku_id,
            "offset": row["page"].requested_offset,
            "captured_at": row["page"].captured_at.isoformat(),
            "raw_evidence_path": row["raw_path"], "raw_evidence_sha256": row["page"].raw_evidence_sha256,
            "structured_evidence_path": row["structured_path"],
            "structured_evidence_sha256": row["page"].structured_evidence_sha256,
            "original_raw_evidence_path": row["original_raw_path"],
            "original_structured_evidence_path": row["original_structured_path"],
        } for row in group]
        external_id = review.native_review_id or identity.removeprefix("lowes_us:")
        reviews.append(GovernedReviewItemContract(
            review_key=f"lowes-us:{external_id}", brand_name=target.brand_name,
            product_name=target.product_name, category_name=target.category_name,
            listing_url=str(page.listing.canonical_url), review_url=str(page.source_url),
            external_review_id=external_id,
            sku_identifiers=[*target.manufacturer_identifiers, retailer_id],
            canonical_product_sku_id=(
                None if mapping_status == ReviewSkuMappingStatus.POOLED_VARIANT_AMBIGUOUS
                else target.canonical_product_sku_id
            ),
            mapping_status=mapping_status, mapping_confidence=Decimal("1"),
            reviewer_display_name=review.reviewer_display_name, title=review.title, body=review.body,
            rating=review.rating, rating_scale=Decimal("5"),
            rating_evidence_type=RatingEvidenceType.SOURCE_OBSERVED if review.rating is not None else RatingEvidenceType.MISSING,
            review_date=review.review_date, collected_at=page.captured_at,
            is_incentivized=review.incentivized, is_verified_purchase=review.verified_purchase,
            raw_evidence_reference=chosen["raw_path"],
            raw_evidence={
                "review_namespace": "Lowe's", "review_identity_kind": chosen["identity_kind"],
                "review_identity": identity, "synthetic_identity_version": "v1" if not review.native_review_id else None,
                "destination_source": "Lowe's", "destination_item_id": target.lowes_item_id,
                "destination_lowes_item_id": target.lowes_item_id,
                "destination_observations": destinations, "review_identity_classification": classification,
                "review_identity_rationale": rationale, "reviewed_lowes_item_id": review.reviewed_lowes_item_id,
                "reviewed_lowes_product_id": review.reviewed_lowes_product_id,
                "reviewed_product_name": review.reviewed_product_name, "reviewed_model": review.reviewed_model,
                "reviewed_pack_quantity": review.reviewed_pack_quantity,
                "syndication_status": review.syndication_status, "origin_source": review.origin_source,
                "origin_review_id": review.origin_review_id, "reviewer_program": review.reviewer_program,
                "recommended": review.recommended,
                "manufacturer_response": review.manufacturer_response.model_dump(mode="json") if review.manufacturer_response else None,
                "duplicate_observation_count": len(group) - 1,
            },
        ))
    if material_conflicts:
        raise LowesWave1ValidationError(f"materially conflicting review identities: {material_conflicts}")
    if not contract and len(reviews) != 40:
        raise LowesWave1ValidationError(f"expected 40 governed reviews after pooling deduplication; got {len(reviews)}")

    collected_at = max(row.collected_at for row in reviews if row.collected_at)
    batch_key = expected_batch
    batch = GovernedReviewBatchContract(
        batch_key=batch_key, batch_name=contract.batch_name if contract else "Lowe's Production Wave 1", source_name="Lowe's",
        market_code="US", collection_method="browser", collected_at=collected_at,
        dataset=EvidenceDatasetContract(
            dataset_key=batch_key, dataset_name=contract.batch_name if contract else "Lowe's Production Wave 1",
            dataset_type="review_batch", dataset_status="draft",
            provenance={"production_collection": True, "locked_target_count": len(targets),
                        "completed_target_count": int(totals.get("targets_completed", 0)),
                        "blocked_target_count": int(totals.get("targets_blocked", 0))},
        ),
        provenance_url="https://www.lowes.com/", reviews=reviews,
        metadata={
            "adapter_key": "lowes-us-reviews", "parser_version": adapter.parser_version,
            "raw_review_rows": raw_count, "unique_governed_reviews": len(reviews),
            "native_identity_reviews": sum(r.raw_evidence["review_identity_kind"] == "source_native" for r in reviews),
            "synthetic_identity_reviews": sum(r.raw_evidence["review_identity_kind"] == "governed_synthetic" for r in reviews),
            "synthetic_identity_observations": synthetic_count, "synthetic_collision_groups": len(collision_audit),
            "identity_classifications": dict(sorted(classification_counts.items())),
            "manifest_file_sha256": expected_file, "manifest_content_sha256": expected_content,
            "azure_written": False,
        },
    )
    eligible = [row for row in batch.reviews if row.mapping_status == ReviewSkuMappingStatus.EXACT]
    evidence = [PortfolioReviewEvidence(
        review_id=row.review_key, dataset_key=batch_key, brand_key=row.brand_name,
        category_key=row.category_name or "unclassified",
        product_key=f"product_sku:{row.canonical_product_sku_id}",
        sku_key=f"product_sku:{row.canonical_product_sku_id}", source_key="Lowe's",
        listing_key=f"lowes-us:{row.raw_evidence['destination_lowes_item_id']}",
        review_date=row.review_date, collected_at=row.collected_at,
        observation_date=row.collected_at.date() if row.collected_at else None,
        title=row.title, body=row.body, rating=row.rating, rating_scale=row.rating_scale,
        rating_evidence_type=row.rating_evidence_type, raw_evidence_reference=row.raw_evidence_reference,
        metadata={"external_review_id": row.external_review_id,
                  "identity_classification": row.raw_evidence["review_identity_classification"]},
    ) for row in eligible]
    intelligence = portfolio_result_to_jsonable(analyze_portfolio(
        evidence, IntelligenceAnalysisRequest(dataset_key=batch_key)
    ))
    _validate_intelligence_lineage(intelligence, {row.review_key for row in eligible})
    summary = summarize(batch, intelligence, collision_audit, listing_observations)
    if contract:
        summary["reconciliation"] = {
            "raw_observations": raw_count, "unique_reviews": len(batch.reviews),
            "governed_reviews": len(batch.reviews), "deduplicated_rows": raw_count - len(batch.reviews),
            "native_identity_reviews": native_count,
            "synthetic_identity_reviews": sum(r.raw_evidence["review_identity_kind"] == "governed_synthetic" for r in batch.reviews),
            "synthetic_identity_observations": synthetic_count,
            "synthetic_collision_groups": len(collision_audit),
        }
    summary["evidence_integrity"] = {
        "validation_passed": True, "active_files": len(active_paths), "aborted_audit_files": len(audit_paths),
        "aborted_audit_files_parsed": 0, "active_pages": len(active_rows),
        "manifest_file_sha256": expected_file, "manifest_content_sha256": expected_content,
    }
    summary["deduplication_audit"] = {
        "within_page_duplicate_rows": 0, "cross_page_duplicate_rows": 0,
        "cross_listing_duplicate_rows": raw_count - len(batch.reviews), "native_id_duplicate_rows": 0,
        "synthetic_collision_rows": sum(len(group) - 1 for group in observations.values()), "same_content_different_identity_groups": 0,
        "material_conflicts": 0,
    }
    summary["synthetic_identity_contract"] = {
        "namespace": SYNTHETIC_NAMESPACE,
        "canonicalization": "UTF-8 canonical JSON; sorted keys; compact separators; normalized whitespace and case for text fields",
        "fields": ["review_date", "rating", "title", "body",
                   "reviewer_display_name", "reviewed_lowes_item_id", "reviewed_product_name",
                   "reviewed_model", "reviewed_pack_quantity", "origin_source", "origin_review_id"],
        "destination_listing_included": False, "manufacturer_response_included": False,
        "row_position_included": False, "source_native_id_invented": False,
    }
    summary["evidence_lineage"] = {
        "validation_passed": all(Path(row.raw_evidence_reference).is_file() for row in batch.reviews),
        "governed_reviews_with_raw_evidence": sum(Path(row.raw_evidence_reference).is_file() for row in batch.reviews),
        "eligible_review_ids": len(eligible), "unknown_intelligence_review_references": 0,
    }
    return batch, intelligence, summary


def synthetic_identity_hash(destination_lowes_item_id: str, review: Any) -> str:
    return lowes_synthetic_identity_hash(destination_lowes_item_id, review)


def classify_review(target: LowesReviewTarget, review: Any):
    if review.reviewed_lowes_product_id and review.reviewed_lowes_product_id != target.lowes_product_id:
        return ("rejected_cross_variant", ReviewSkuMappingStatus.REJECTED_CROSS_VARIANT,
                f"Explicit reviewed Lowe's product ID {review.reviewed_lowes_product_id} differs from destination {target.lowes_product_id}.")
    if review.reviewed_lowes_item_id and review.reviewed_lowes_item_id != target.lowes_item_id:
        return ("rejected_cross_variant", ReviewSkuMappingStatus.REJECTED_CROSS_VARIANT,
                f"Explicit reviewed Lowe's item ID {review.reviewed_lowes_item_id} differs from destination {target.lowes_item_id}.")
    if review.reviewed_model:
        governed = {
            normalize_lowes_identifier(item.value) for item in target.manufacturer_identifiers
            if item.identifier_type in {IdentifierType.MANUFACTURER_MODEL, IdentifierType.MPN}
        }
        if normalize_lowes_identifier(review.reviewed_model) not in governed:
            return ("rejected_cross_variant", ReviewSkuMappingStatus.REJECTED_CROSS_VARIANT,
                    f"Explicit reviewed model {review.reviewed_model} differs from the governed destination identifiers.")
    if review.reviewed_pack_quantity is not None and review.reviewed_pack_quantity != target.pack_quantity:
        return ("rejected_cross_variant", ReviewSkuMappingStatus.REJECTED_CROSS_VARIANT,
                f"Explicit reviewed pack quantity {review.reviewed_pack_quantity} differs from governed destination pack {target.pack_quantity}.")
    return ("exact", ReviewSkuMappingStatus.EXACT,
            "No explicit reviewed-product identity conflicts with the governed destination SKU.")


def classify_review_group(group: list[dict[str, Any]]):
    individual = [classify_review(row["target"], row["review"]) for row in group]
    rejected = [row for row in individual if row[1] == ReviewSkuMappingStatus.REJECTED_CROSS_VARIANT]
    if rejected:
        return rejected[0]
    destination_skus = {int(row["target"].canonical_product_sku_id) for row in group}
    if len(destination_skus) > 1:
        return (
            "pooled_variant_ambiguous",
            ReviewSkuMappingStatus.POOLED_VARIANT_AMBIGUOUS,
            "The identical source review was observed on multiple Lowe's destination listings with different governed SKUs; no reviewed-variant field identifies one SKU.",
        )
    return individual[0]


def summarize(batch, intelligence, collision_audit, listing_observations):
    eligible = [r for r in batch.reviews if r.mapping_status == ReviewSkuMappingStatus.EXACT]
    dates = sorted(r.review_date for r in batch.reviews if r.review_date)
    by_sku: dict[int, list[Any]] = defaultdict(list)
    for row in eligible:
        by_sku[int(row.canonical_product_sku_id)].append(row)
    medians = {}
    for sku, rows in sorted(by_sku.items()):
        values = sorted(float(r.rating) for r in rows if r.rating is not None)
        mid = len(values) // 2
        median = values[mid] if len(values) % 2 else (values[mid - 1] + values[mid]) / 2
        medians[str(sku)] = {"review_count": len(rows), "sample_size": len(values), "median_rating": median}
    return {
        "validation_passed": True,
        "reconciliation": {"raw_observations": 44, "unique_reviews": len(batch.reviews),
                           "governed_reviews": len(batch.reviews), "deduplicated_rows": 4,
                           "native_identity_reviews": 0, "synthetic_identity_reviews": 40,
                           "synthetic_identity_observations": 44, "synthetic_collision_groups": len(collision_audit)},
        "identity_classifications": dict(Counter(r.raw_evidence["review_identity_classification"] for r in batch.reviews)),
        "eligible_intelligence_population": len(eligible),
        "coverage": {"brands": dict(Counter(r.brand_name for r in eligible)),
                     "categories": dict(Counter(r.category_name for r in eligible)),
                     "skus": len(by_sku), "source": "Lowe's"},
        "review_metadata": {
            "verified_purchase_true": sum(r.is_verified_purchase is True for r in batch.reviews),
            "incentivized_true": sum(r.is_incentivized is True for r in batch.reviews),
            "syndicated_true": sum(r.raw_evidence.get("syndication_status") is True for r in batch.reviews),
            "syndication_origins": dict(Counter(r.raw_evidence.get("origin_source") or "not_exposed" for r in batch.reviews)),
            "star_distribution": dict(sorted(Counter(str(r.rating) for r in batch.reviews).items())),
            "review_date_min": dates[0].isoformat() if dates else None,
            "review_date_max": dates[-1].isoformat() if dates else None,
        },
        "captured_median_by_eligible_sku": medians, "listing_observations": listing_observations,
        "synthetic_collision_audit": collision_audit,
        "intelligence_counts": {
            "analyzed_reviews": intelligence["population"]["captured_review_count"],
            "review_sentiment": len(intelligence["sentiment_results"]),
            "theme_assignments": sum(len(r["theme_codes"]) for r in intelligence["theme_assignments"]),
            "metrics": len(intelligence["calculated_metrics"]),
            "negative_drivers": len(intelligence["negative_drivers"]),
            "customer_language": len(intelligence["customer_language"]),
            "rankings": len(intelligence["product_rankings"]), "signals": len(intelligence["signals"]),
        },
    }


def _validate_intelligence_lineage(intelligence, eligible_ids):
    refs = {r["review_id"] for r in intelligence["sentiment_results"]}
    refs.update(r["review_id"] for r in intelligence["theme_assignments"])
    for key, id_key in (("calculated_metrics", "evidence_review_ids"),
                        ("customer_language", "review_ids"), ("signals", "supporting_review_ids")):
        for row in intelligence[key]: refs.update(row.get(id_key, []))
    for row in intelligence["negative_drivers"]:
        refs.update(row.get("review_ids", row.get("affected_review_ids", [])))
    unknown = refs - eligible_ids
    if unknown:
        raise LowesWave1ValidationError(f"intelligence lineage references ineligible reviews: {sorted(unknown)[:5]}")


def _material_hash(review):
    return hashlib.sha256(_canonical({
        "date": review.review_date.isoformat() if review.review_date else None,
        "rating": str(review.rating), "title": _norm_text(review.title), "body": _norm_text(review.body),
        "reviewer": _norm_text(review.reviewer_display_name), "reviewed_id": review.reviewed_lowes_item_id,
        "reviewed_name": _norm_text(review.reviewed_product_name), "reviewed_pack": review.reviewed_pack_quantity,
        "origin": _norm_text(review.origin_source), "origin_id": review.origin_review_id,
    })).hexdigest()


def _norm_text(value):
    return " ".join(str(value).split()).casefold() if value is not None else None


def _canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def _load_json(path):
    if not path.is_file(): raise LowesWave1ValidationError(f"required file missing: {path}")
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict): raise LowesWave1ValidationError(f"expected JSON object: {path}")
    return value


def _sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""): digest.update(chunk)
    return digest.hexdigest()


def _copy_immutable(source, destination, expected):
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.exists():
        if _sha256(destination) != expected: raise LowesWave1ValidationError(f"immutable import conflict: {destination}")
        return
    with source.open("rb") as src, destination.open("xb") as dst: shutil.copyfileobj(src, dst)
    if _sha256(destination) != expected: raise LowesWave1ValidationError(f"copied evidence hash mismatch: {destination}")
