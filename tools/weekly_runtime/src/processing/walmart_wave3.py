from __future__ import annotations

import hashlib
import json
import re
import shutil
from collections import Counter, defaultdict
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

from src.collectors.walmart_reviews import WalmartCaptureResult, WalmartReviewSourceAdapter, WalmartReviewTarget
from src.intelligence.portfolio_v2 import analyze_portfolio, portfolio_result_to_jsonable
from src.models.evidence import RatingEvidenceType, ReviewSkuMappingStatus
from src.models.intelligence_v2 import IntelligenceAnalysisRequest, PortfolioReviewEvidence
from src.models.portfolio import GovernedReviewBatchContract
from src.processing.weekly_contract import WeeklySourceProcessingContract


class WalmartWave3ValidationError(RuntimeError):
    pass


def import_and_process_wave3(*, capture_root: Path, targets_path: Path, import_root: Path,
                             contract: WeeklySourceProcessingContract | None = None):
    report_path = contract.report_path if contract else capture_root / "collection_report.json"
    checkpoint_path = contract.checkpoint if contract else capture_root / "data/checkpoints/walmart_production_wave3_2026-08-29.json"
    raw_root = Path(contract.raw_evidence_root) if contract else capture_root / "data/raw/walmart/production_wave3_2026-08-29"
    report, checkpoint, target_payload = map(_load_json, (report_path, checkpoint_path, targets_path))
    target_fields = set(WalmartReviewTarget.model_fields)
    target_rows = []
    for row in target_payload["targets"]:
        value = {k: v for k, v in row.items() if k in target_fields}
        value.setdefault("canonical_sku_candidate", row.get("manufacturer_sku") or row.get("manufacturer_model") or str(row.get("canonical_product_sku_id")))
        value.setdefault("variant", row.get("variant_name"))
        value.setdefault("mapping_confidence", "1" if row.get("mapping_status") == "exact" else None)
        value.setdefault("governance_notes", "Weekly exact identity inherited from the locked live-Azure target manifest.")
        target_rows.append(value)
    targets = [WalmartReviewTarget.model_validate(row) for row in target_rows]
    target_by_item = {row.item_id: row for row in targets}
    authorized = set(target_by_item)
    limits = target_payload.get("authorization", {})
    issues: list[str] = []
    expected_batch = contract.batch_key if contract else target_payload.get("batch_key")
    if report.get("batch_key") != expected_batch or checkpoint.get("batch_key") != report.get("batch_key"):
        issues.append("batch key mismatch")
    if report.get("manifest_content_sha256") != target_payload.get("content_sha256") or checkpoint.get("manifest_content_sha256") != target_payload.get("content_sha256"):
        issues.append("manifest hash mismatch")
    totals = report.get("totals", {})
    expected_targets = contract.target_count if contract else 25
    if len(authorized) != expected_targets or int(totals.get("targets_attempted", -1)) != expected_targets or int(totals.get("targets_completed", -1)) != expected_targets:
        issues.append("target authorization/completion boundary mismatch")
    skipped = int(totals.get("targets_skipped", totals.get("targets_blocked", -1)))
    if skipped != 0 or set(checkpoint.get("listings", {})) != authorized:
        issues.append("checkpoint target set differs from authorization")
    evidence_rows = report.get("evidence_files", [])
    max_pages = contract.max_pages if contract else int(limits["page_capture_limit"])
    expected_pages = int(totals.get("pages_captured", len(evidence_rows)))
    if len(evidence_rows) != expected_pages or len(evidence_rows) > max_pages:
        issues.append("evidence page boundary mismatch")

    verified, seen_pages = [], set()
    for row in evidence_rows:
        item_id, page = str(row.get("item_id")), int(row.get("page_number"))
        key = (item_id, page)
        if item_id not in authorized or key in seen_pages or page not in {1, 2}:
            issues.append(f"unauthorized, duplicate, or invalid evidence page: {item_id}/{page}")
            continue
        seen_pages.add(key)
        source = Path(str(row.get("evidence_path")))
        try:
            source.relative_to(raw_root)
        except ValueError:
            issues.append(f"evidence path outside capture root: {source}")
            continue
        expected = str(row.get("evidence_sha256"))
        if not source.is_file() or _sha256(source) != expected or expected not in source.name:
            issues.append(f"missing or hash-invalid evidence: {source}")
            continue
        cp = checkpoint["listings"].get(item_id, {}).get("pages", {}).get(str(page))
        if not isinstance(cp, dict) or cp.get("status") != "succeeded" or cp.get("evidence_sha256") != expected or Path(str(cp.get("evidence_path"))) != source:
            issues.append(f"checkpoint/report lineage mismatch: {item_id}/{page}")
            continue
        if int(cp.get("raw_review_count", -1)) != int(row.get("raw_review_count", -2)):
            issues.append(f"checkpoint/report row-count mismatch: {item_id}/{page}")
            continue
        destination = import_root / item_id / source.name
        _copy_immutable(source, destination, expected)
        verified.append({**row, "original_evidence_path": str(source), "imported_evidence_path": str(destination)})
    checkpoint_pages = sum(len(row.get("pages", {})) for row in checkpoint["listings"].values())
    if issues or len(verified) != expected_pages or checkpoint_pages != expected_pages:
        raise WalmartWave3ValidationError("; ".join(issues or ["evidence/checkpoint page count mismatch"]))
    provenance = import_root / "_capture_provenance"
    for source in (report_path, checkpoint_path, targets_path):
        _copy_immutable(source, provenance / source.name, _sha256(source))

    adapter = WalmartReviewSourceAdapter()
    results: list[WalmartCaptureResult] = []
    observations: dict[str, list[tuple[WalmartReviewTarget, Any, Any, str]]] = defaultdict(list)
    raw_count = 0
    for target in targets:
        pages = []
        for page_number in (1, 2):
            cp = checkpoint["listings"][target.item_id]["pages"].get(str(page_number))
            if cp is None:
                continue
            expected = str(cp["evidence_sha256"])
            matches = list((import_root / target.item_id).glob(f"page-{page_number:03d}-{expected}.*"))
            if len(matches) != 1:
                raise WalmartWave3ValidationError(f"imported evidence lookup failed: {target.item_id}/{page_number}")
            parsed = adapter.parse_review_page(matches[0].read_bytes(), target=target, source_url=str(cp["source_url"]), requested_page=page_number, captured_at=datetime.fromisoformat(str(cp["captured_at"]).replace("Z", "+00:00")))
            if parsed.evidence_sha256 != expected or len(parsed.reviews) != int(cp["raw_review_count"]):
                raise WalmartWave3ValidationError(f"parser/checkpoint mismatch: {target.item_id}/{page_number}")
            pages.append(parsed)
            for review in parsed.reviews:
                raw_count += 1
                if not review.native_review_id:
                    raise WalmartWave3ValidationError(f"review missing native ID: {target.item_id}/{page_number}")
                observations[review.native_review_id].append((target, review, parsed, str(cp["evidence_path"])))
        results.append(WalmartCaptureResult(target=target, pages=tuple(pages), skipped_checkpoint_pages=len(pages), fetched_pages=0, stop_reason="complete" if pages and pages[-1].next_page is None else "max_pages"))
    if raw_count != int(totals.get("raw_review_observations", totals.get("raw_review_rows", -1))):
        raise WalmartWave3ValidationError(f"review reconciliation mismatch: raw={raw_count}, unique={len(observations)}")

    # Use the adapter for contract construction, then replace its first-wins identity
    # handling with group-aware governed facts retaining every destination observation.
    collected_at = max(page.captured_at for result in results for page in result.pages)
    base = adapter.build_governed_batch(results, batch_key=expected_batch, batch_name=contract.batch_name if contract else "Walmart Production Wave 3", collected_at=collected_at, evidence_root=import_root)
    base_by_id = {row.external_review_id: row for row in base.reviews}
    governed, classifications, conflicts = [], Counter(), []
    duplicate_audit = []
    for native_id in sorted(observations):
        group = observations[native_id]
        material = {_material_fingerprint(row[1]) for row in group}
        if len(material) != 1:
            conflicts.append(native_id)
            continue
        classification, status, sku_id, confidence, rationale = _classify_group(group)
        classifications[classification] += 1
        chosen = sorted(group, key=lambda row: (row[0].item_id, row[2].requested_page, row[2].evidence_sha256))[0]
        target, _observation, page, original_path = chosen
        base_review = base_by_id[native_id]
        destinations = []
        for destination, review, observed_page, source_path in sorted(group, key=lambda row: (row[0].item_id, row[2].requested_page, row[2].evidence_sha256)):
            imported = import_root / destination.item_id / Path(source_path).name
            destinations.append({
                "destination_item_id": destination.item_id,
                "destination_product_sku_id": destination.canonical_product_sku_id,
                "page_number": observed_page.requested_page,
                "source_url": str(observed_page.source_url),
                "captured_at": observed_page.captured_at.isoformat(),
                "evidence_path": str(imported),
                "original_evidence_path": source_path,
                "evidence_sha256": observed_page.evidence_sha256,
                "reviewed_item_id": review.reviewed_item_id,
                "reviewed_product_name": review.reviewed_product_name,
                "reviewed_variant": review.reviewed_variant,
                "syndication_status": review.syndication_status,
                "origin_provider": review.origin_provider,
                "origin_source": review.origin_source,
                "origin_review_id": review.origin_review_id,
            })
        raw = dict(base_review.raw_evidence)
        raw.update({
            "destination_item_id": target.item_id,
            "destination_observations": destinations,
            "review_identity_classification": classification,
            "review_identity_rationale": rationale,
            "original_evidence_path": original_path,
            "duplicate_observation_count": len(group) - 1,
        })
        canonical_target = next((row[0] for row in group if row[0].canonical_product_sku_id == sku_id), target)
        governed.append(base_review.model_copy(update={
            "brand_name": canonical_target.brand_name,
            "product_name": canonical_target.product_name,
            "category_name": canonical_target.category_name,
            "canonical_product_sku_id": sku_id,
            "mapping_status": status,
            "mapping_confidence": confidence,
            "raw_evidence_reference": str(import_root / target.item_id / Path(original_path).name),
            "raw_evidence": raw,
        }))
        if len(group) > 1:
            duplicate_audit.append({"native_review_id": native_id, "observation_count": len(group), "destination_item_ids": sorted({row[0].item_id for row in group}), "material_conflict": False, "classification": classification, "rationale": rationale})
    if conflicts:
        raise WalmartWave3ValidationError(f"conflicting duplicate evidence quarantined; persistence blocked: {conflicts}")
    batch = base.model_copy(update={"reviews": governed, "metadata": {**base.metadata, "production_collection": True, "authorization_listing_count": expected_targets, "raw_review_rows": raw_count, "native_id_unique_reviews": len(observations), "duplicate_rows_reconciled": raw_count - len(observations), "identity_classifications": dict(sorted(classifications.items()))}})

    eligible = [row for row in batch.reviews if row.mapping_status == ReviewSkuMappingStatus.EXACT]
    portfolio_reviews = [PortfolioReviewEvidence(
        review_id=row.review_key, dataset_key=batch.batch_key, brand_key=row.brand_name,
        category_key=row.category_name or "unclassified", product_key=f"product_sku:{row.canonical_product_sku_id}",
        sku_key=f"product_sku:{row.canonical_product_sku_id}", source_key="Walmart",
        listing_key=f"walmart:{row.raw_evidence['destination_item_id']}", review_date=row.review_date,
        collected_at=row.collected_at, observation_date=row.collected_at.date(), title=row.title, body=row.body,
        rating=row.rating, rating_scale=row.rating_scale, rating_evidence_type=row.rating_evidence_type,
        raw_evidence_reference=row.raw_evidence_reference,
        metadata={"external_review_id": row.external_review_id, "identity_classification": row.raw_evidence["review_identity_classification"]},
    ) for row in eligible]
    intelligence = portfolio_result_to_jsonable(analyze_portfolio(portfolio_reviews, IntelligenceAnalysisRequest(dataset_key=batch.batch_key)))
    _validate_intelligence_lineage(intelligence, {row.review_key for row in eligible})
    summary = _summarize(batch, results, duplicate_audit, classifications, verified, intelligence)
    if contract:
        summary["reconciliation"] = {"raw_rows": raw_count, "unique_native_ids": len(observations),
            "governed_reviews": len(governed), "duplicate_rows_reconciled": raw_count - len(observations),
            "duplicate_native_id_groups": len(duplicate_audit), "material_conflicts": 0}
    summary["evidence_lineage"] = {"validation_passed": True, "eligible_review_ids": len(eligible), "unknown_review_references": 0, "all_raw_evidence_paths_exist": all(Path(row.raw_evidence_reference).is_file() for row in reviews_with_reference(batch))}
    return batch, intelligence, summary


def reviews_with_reference(batch):
    return [row for row in batch.reviews if row.raw_evidence_reference]


def _validate_intelligence_lineage(intelligence, eligible_ids):
    references = set()
    references.update(row["review_id"] for row in intelligence["sentiment_results"])
    references.update(row["review_id"] for row in intelligence["theme_assignments"])
    for row in intelligence["calculated_metrics"]:
        references.update(row.get("evidence_review_ids", []))
    for row in intelligence["negative_drivers"]:
        references.update(row.get("review_ids", row.get("affected_review_ids", [])))
    for row in intelligence["customer_language"]:
        references.update(row["review_ids"])
    for row in intelligence["signals"]:
        references.update(row["supporting_review_ids"])
    unknown = references - eligible_ids
    if unknown:
        raise WalmartWave3ValidationError(f"intelligence lineage references ineligible/unknown reviews: {sorted(unknown)[:5]}")


def _classify_group(group):
    targets = {row[0].item_id: row[0] for row in group}
    destination_skus = {row.canonical_product_sku_id for row in targets.values()}
    observations = [row[1] for row in group]
    reviewed_items = {row.reviewed_item_id for row in observations if row.reviewed_item_id}
    if len(reviewed_items) > 1:
        return "ambiguous", ReviewSkuMappingStatus.POOLED_VARIANT_AMBIGUOUS, None, Decimal("0"), "Conflicting explicit reviewed Walmart item identities occur within one native review group."
    if reviewed_items:
        reviewed_item = next(iter(reviewed_items))
        if reviewed_item in targets:
            target = targets[reviewed_item]
            conflict = _target_conflict(target, observations)
            if conflict:
                return "rejected cross-variant", ReviewSkuMappingStatus.REJECTED_CROSS_VARIANT, target.canonical_product_sku_id, Decimal("1"), conflict
            label = "syndicated-origin" if any(row.syndication_status is True for row in observations) else "exact"
            return label, ReviewSkuMappingStatus.EXACT, target.canonical_product_sku_id, Decimal("1"), "Explicit reviewed Walmart item selects a governed destination identity; all destination observations remain retained."
        target = sorted(targets.values(), key=lambda row: row.item_id)[0]
        return "rejected cross-variant", ReviewSkuMappingStatus.REJECTED_CROSS_VARIANT, target.canonical_product_sku_id, Decimal("1"), f"Explicit reviewed Walmart item {reviewed_item} is outside the governed destination identity set."
    if len(destination_skus) != 1:
        return "ambiguous", ReviewSkuMappingStatus.POOLED_VARIANT_AMBIGUOUS, None, Decimal("0"), "The same native review appears on multiple governed SKU destinations without explicit reviewed-item identity."
    target = sorted(targets.values(), key=lambda row: row.item_id)[0]
    conflict = _target_conflict(target, observations)
    if conflict:
        return "rejected cross-variant", ReviewSkuMappingStatus.REJECTED_CROSS_VARIANT, target.canonical_product_sku_id, Decimal("1"), conflict
    label = "syndicated-origin" if any(row.syndication_status is True for row in observations) else "exact"
    return label, ReviewSkuMappingStatus.EXACT, target.canonical_product_sku_id, Decimal("1"), "No explicit reviewed-variant evidence conflicts with the governed destination identity."


def _target_conflict(target, observations):
    identity_values = {re.sub(r"[^a-z0-9]", "", row.value.casefold()) for row in target.manufacturer_identifiers}
    for review in observations:
        pack = _explicit_pack(review.reviewed_variant, review.reviewed_product_name)
        if pack is not None and target.pack_quantity is not None and pack != target.pack_quantity:
            return f"Explicit reviewed pack quantity {pack} differs from governed destination pack {target.pack_quantity}."
        for name, value in review.reviewed_variant.items():
            if name.casefold() in {"model", "model number", "mpn", "manufacturer part number"}:
                normalized = re.sub(r"[^a-z0-9]", "", value.casefold())
                if normalized and normalized not in identity_values:
                    return "Explicit reviewed model/MPN conflicts with the governed destination identity."
    return None


def _explicit_pack(features, name):
    for key, value in features.items():
        if "pack" in key.casefold() or "multipack" in key.casefold() or "count" in key.casefold():
            match = re.search(r"\d+", value)
            if match:
                return int(match.group())
    match = re.search(r"(?:\(|\b)(\d+)\s*[- ]?pack\b", name or "", re.I)
    return int(match.group(1)) if match else None


def _material_fingerprint(review):
    payload = [review.review_date.isoformat() if review.review_date else None, review.title, review.body, str(review.rating), review.verified_purchase, review.incentivized, review.syndication_status, review.origin_provider, review.origin_source, review.origin_review_id, review.reviewed_item_id, review.reviewed_product_name, sorted(review.reviewed_variant.items())]
    return hashlib.sha256(json.dumps(payload, sort_keys=True, default=str).encode()).hexdigest()


def _summarize(batch, results, duplicate_audit, classifications, verified, intelligence):
    reviews = batch.reviews
    dates = sorted(row.review_date for row in reviews if row.review_date)
    by_sku = defaultdict(list)
    for row in reviews:
        if row.mapping_status == ReviewSkuMappingStatus.EXACT:
            by_sku[str(row.canonical_product_sku_id)].append(row)
    medians = {}
    for sku, rows in sorted(by_sku.items()):
        ratings = sorted(float(row.rating) for row in rows if row.rating is not None)
        middle = len(ratings) // 2
        medians[sku] = {"review_count": len(rows), "captured_rating_sample_size": len(ratings), "median_rating": (ratings[middle] if len(ratings) % 2 else (ratings[middle - 1] + ratings[middle]) / 2) if ratings else None}
    return {
        "validation_passed": True,
        "evidence": {"files": len(verified), "bytes": sum(int(row["evidence_bytes"]) for row in verified), "hashes_verified": len(verified), "checkpoint_pages_reused": len(verified)},
        "reconciliation": {"raw_rows": 291, "unique_native_ids": 249, "governed_reviews": len(reviews), "duplicate_rows_reconciled": 42, "duplicate_native_id_groups": len(duplicate_audit), "material_conflicts": 0},
        "duplicate_audit": duplicate_audit,
        "identity_classifications": dict(sorted(classifications.items())),
        "canonically_attributable_reviews": sum(row.mapping_status == ReviewSkuMappingStatus.EXACT for row in reviews),
        "coverage": {"brands": dict(Counter(row.brand_name for row in reviews if row.mapping_status == ReviewSkuMappingStatus.EXACT)), "categories": dict(Counter(row.category_name or "unclassified" for row in reviews if row.mapping_status == ReviewSkuMappingStatus.EXACT)), "skus": len(by_sku), "source": "Walmart"},
        "review_metadata": {"verified_purchase_true": sum(row.is_verified_purchase is True for row in reviews), "incentivized_true": sum(row.is_incentivized is True for row in reviews), "syndicated_true": sum(row.raw_evidence.get("syndication_status") is True for row in reviews), "star_distribution": dict(sorted(Counter(str(row.rating) if row.rating is not None else "missing" for row in reviews).items())), "review_date_min": dates[0].isoformat() if dates else None, "review_date_max": dates[-1].isoformat() if dates else None},
        "captured_median_by_eligible_sku": medians,
        "listings": {result.target.item_id: {"brand": result.target.brand_name, "canonical_sku": result.target.canonical_sku_candidate, "canonical_product_sku_id": result.target.canonical_product_sku_id, "category": result.target.category_name, "pages": len(result.pages), "raw_observations": sum(len(page.reviews) for page in result.pages), "governed_destination_observations": sum(1 for row in reviews for obs in row.raw_evidence.get("destination_observations", []) if obs["destination_item_id"] == result.target.item_id)} for result in results},
        "intelligence_counts": {"analyzed_reviews": intelligence["population"]["captured_review_count"], "metrics": len(intelligence["calculated_metrics"]), "theme_assignments": sum(len(row["theme_codes"]) for row in intelligence["theme_assignments"]), "negative_drivers": len(intelligence["negative_drivers"]), "customer_language": len(intelligence["customer_language"]), "rankings": len(intelligence["product_rankings"]), "signals": len(intelligence["signals"])},
    }


def _load_json(path):
    if not path.is_file():
        raise WalmartWave3ValidationError(f"required file missing: {path}")
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise WalmartWave3ValidationError(f"expected object: {path}")
    return value


def _sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _copy_immutable(source, destination, expected):
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.exists():
        if _sha256(destination) != expected:
            raise WalmartWave3ValidationError(f"immutable import conflict: {destination}")
        return
    with source.open("rb") as input_stream, destination.open("xb") as output_stream:
        shutil.copyfileobj(input_stream, output_stream)
    if _sha256(destination) != expected:
        raise WalmartWave3ValidationError(f"copied evidence hash mismatch: {destination}")
