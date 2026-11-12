"""Run-specific binding around the proven retailer evidence processors."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from src.intelligence.portfolio_v2 import analyze_portfolio, portfolio_result_to_jsonable
from src.models.evidence import ReviewSkuMappingStatus
from src.models.intelligence_v2 import IntelligenceAnalysisRequest, PortfolioReviewEvidence
from src.orchestration.weekly import canonical_sha256, plan_weekly_review_overlap, sha256_file
from src.processing.weekly_contract import WeeklySourceProcessingContract


class WeeklySourceProcessingError(RuntimeError):
    pass


def load_contract(path: Path) -> WeeklySourceProcessingContract:
    payload = _load_json(path)
    claimed = payload.pop("contract_sha256", None)
    if claimed != canonical_sha256(payload):
        raise WeeklySourceProcessingError("processing contract hash mismatch")
    contract = WeeklySourceProcessingContract.from_dict(payload)
    if sha256_file(contract.manifest_path) != contract.target_manifest_sha256:
        raise WeeklySourceProcessingError("locked target manifest file hash mismatch")
    manifest = _load_json(contract.manifest_path)
    if manifest.get("content_sha256") != contract.target_manifest_content_sha256:
        raise WeeklySourceProcessingError("locked target manifest content hash mismatch")
    return contract


def validate_weekly_capture(contract: WeeklySourceProcessingContract) -> dict[str, Any]:
    """Validate Work's standardized envelope before a source parser may run."""
    report = _load_json(contract.report_path)
    checkpoint = _load_json(contract.checkpoint)
    manifest = _load_json(contract.manifest_path)
    issues: list[str] = []
    expected = {
        "run_id": contract.run_id, "source_key": contract.source_key,
        "batch_key": contract.batch_key,
    }
    for field, value in expected.items():
        if report.get(field) != value or checkpoint.get(field) != value:
            issues.append(f"{field} mismatch")
    hashes = report.get("manifest_hashes", {})
    if not all(value == contract.target_manifest_sha256 for value in (
        hashes.get("expected_file_sha256"), hashes.get("observed_file_sha256"),
        checkpoint.get("manifest_file_sha256"), sha256_file(contract.manifest_path),
    )):
        issues.append("manifest file SHA-256 mismatch")
    if not all(value == contract.target_manifest_content_sha256 for value in (
        hashes.get("expected_content_sha256"), hashes.get("observed_content_sha256"),
        checkpoint.get("manifest_content_sha256"), manifest.get("content_sha256"),
    )):
        issues.append("manifest governed content SHA-256 mismatch")
    if report.get("evidence_schema_version") != contract.evidence_schema_version:
        issues.append("evidence schema mismatch")
    totals = report.get("totals", {})
    attempted = int(totals.get("targets_attempted", -1))
    completed = int(totals.get("targets_completed", -1))
    blocked = int(totals.get("targets_blocked", 0))
    pages = int(totals.get("pages_captured", -1))
    raw = int(totals.get("raw_review_observations", -1))
    if attempted > contract.target_count or completed > contract.target_count:
        issues.append("target authorization boundary exceeded")
    if pages > contract.max_pages or raw > contract.max_raw_reviews:
        issues.append("weekly capture limit exceeded")
    evidence_rows = report.get("evidence_files", [])
    audit_rows = report.get("audit_only_evidence", [])
    target_id_field = {"walmart_us": "item_id", "home_depot_us": "internet_id", "lowes_us": "lowes_product_id"}[contract.source_key]
    authorized = {str(row[target_id_field]) for row in manifest["targets"]}
    active_paths: set[str] = set()
    audit_paths: set[str] = set()
    for row in evidence_rows:
        target = str(row.get(target_id_field) or row.get("target_id") or "")
        if target not in authorized:
            issues.append(f"unauthorized evidence target: {target}")
        for path_key, hash_key in _evidence_pairs(row):
            path = Path(str(row[path_key]))
            digest = str(row[hash_key])
            if not _inside(path, Path(contract.raw_evidence_root)):
                issues.append(f"active evidence outside raw root: {path}")
            elif not path.is_file() or sha256_file(path) != digest:
                issues.append(f"active evidence hash mismatch: {path}")
            active_paths.add(str(path))
    for row in audit_rows:
        for path_key, hash_key in _evidence_pairs(row):
            path = Path(str(row[path_key])); digest = str(row[hash_key])
            if not path.is_file() or sha256_file(path) != digest:
                issues.append(f"audit-only evidence hash mismatch: {path}")
            audit_paths.add(str(path))
    if active_paths & audit_paths:
        issues.append("audit-only evidence entered the active set")
    if len(evidence_rows) != pages:
        issues.append("active page/report count mismatch")
    restart = report.get("restart_verification", {})
    if not restart.get("validation_passed") or int(restart.get("duplicate_refetches", -1)) != 0:
        issues.append("checkpoint restart/hash-reuse validation failed")
    if issues:
        raise WeeklySourceProcessingError("; ".join(issues))
    return {
        "validation_passed": True, "run_id": contract.run_id,
        "source_key": contract.source_key, "targets_attempted": attempted,
        "targets_completed": completed, "targets_blocked": blocked,
        "pages_captured": pages, "raw_reviews": raw,
        "active_evidence_files": len(active_paths), "audit_only_evidence_files": len(audit_paths),
        "checkpoint_reused_pages": int(restart.get("pages_reused_hash_verified", 0)),
        "duplicate_refetches": 0, "issues": [],
    }


def process_weekly_source(contract_path: Path) -> dict[str, Any]:
    contract = load_contract(contract_path)
    capture_validation = validate_weekly_capture(contract)
    kwargs = {"capture_root": Path(contract.capture_root), "targets_path": contract.manifest_path,
              "import_root": contract.import_root, "contract": contract}
    if contract.source_key == "walmart_us":
        from src.processing.walmart_wave3 import import_and_process_wave3
        batch, _all_intelligence, report = import_and_process_wave3(**kwargs)
    elif contract.source_key == "home_depot_us":
        from src.processing.home_depot_wave1 import import_and_process_wave1
        batch, _all_intelligence, report = import_and_process_wave1(**kwargs)
    elif contract.source_key == "lowes_us":
        from src.processing.lowes_wave1 import import_and_process_wave1
        batch, _all_intelligence, report = import_and_process_wave1(**kwargs)
    else:
        raise WeeklySourceProcessingError(f"unsupported weekly source: {contract.source_key}")

    manifest = _load_json(contract.manifest_path)
    baseline = _baseline(manifest)
    observations = []
    item_by_fingerprint: dict[str, Any] = {}
    for item, collected in zip(batch.reviews, batch.to_collected_reviews(), strict=True):
        fingerprint = collected.review_fingerprint.hex()
        material = _material_hash(item)
        item_by_fingerprint[fingerprint] = item
        destinations = item.raw_evidence.get("destination_observations") or [
            {"destination_item_id": item.raw_evidence.get("destination_item_id"),
             "raw_evidence_reference": item.raw_evidence_reference}
        ]
        for destination in destinations:
            observations.append({"external_review_id": item.external_review_id,
                "review_fingerprint_sha256": fingerprint, "material_payload_sha256": material,
                "destination_observation": destination})
    overlap = plan_weekly_review_overlap(observations, baseline)
    if overlap["conflicts"]:
        raise WeeklySourceProcessingError("weekly identity/material conflicts: " + "; ".join(overlap["conflicts"]))
    new_fingerprints = {row["review_fingerprint_sha256"] for row in overlap["new_review_entities"]}
    new_items = [item_by_fingerprint[value] for value in sorted(new_fingerprints)]
    eligible = [row for row in new_items if row.mapping_status == ReviewSkuMappingStatus.EXACT]
    intelligence_input = [_portfolio_review(batch.batch_key, batch.source_name, row) for row in eligible]
    intelligence = (
        portfolio_result_to_jsonable(analyze_portfolio(
            intelligence_input, IntelligenceAnalysisRequest(dataset_key=batch.batch_key)
        )) if intelligence_input else _empty_intelligence(batch.batch_key)
    )
    output_report = {
        **report, "validation_passed": True, "capture_contract": capture_validation,
        "weekly_overlap": overlap, "raw_reviews": capture_validation["raw_reviews"],
        "governed_reviews": len(batch.reviews), "eligible_reviews": len(eligible),
        "exact_mappings": sum(row.mapping_status == ReviewSkuMappingStatus.EXACT for row in batch.reviews),
        "ambiguous_mappings": sum(row.mapping_status == ReviewSkuMappingStatus.POOLED_VARIANT_AMBIGUOUS for row in batch.reviews),
        "rejected_cross_variant_mappings": sum(row.mapping_status == ReviewSkuMappingStatus.REJECTED_CROSS_VARIANT for row in batch.reviews),
        "creates": overlap["create"], "reuses": overlap["reuse_observations"], "conflicts": 0,
        "batch_content_sha256": batch.content_sha256,
        "eligible_new_review_keys": [row.review_key for row in eligible],
        "azure_contacted": False, "writes_enabled": False,
    }
    outputs = (
        (Path(contract.governed_batch_path), batch.model_dump(mode="json", exclude_computed_fields=True)),
        (Path(contract.intelligence_output_path), intelligence),
        (Path(contract.transformation_report_path), output_report),
    )
    for path, payload in outputs:
        _write_json(path, payload)
    return {**output_report, "output_hashes": {str(path): sha256_file(path) for path, _ in outputs}}


def _baseline(manifest: dict[str, Any]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for target in manifest["targets"]:
        resume = target.get("resume", {})
        rows.extend({"external_review_id": value, "review_fingerprint_sha256": ""}
                    for value in resume.get("known_external_review_ids", []))
        rows.extend({"external_review_id": None, "review_fingerprint_sha256": value}
                    for value in resume.get("known_review_fingerprints", []))
    return rows


def _material_hash(item: Any) -> str:
    raw = item.raw_evidence
    material = {
        "review_date": item.review_date.isoformat() if item.review_date else None,
        "rating": str(item.rating) if item.rating is not None else None,
        "title": item.title, "body": item.body,
        "reviewer": item.reviewer_display_name,
        "reviewed_identity": {key: raw.get(key) for key in sorted(raw) if key.startswith("reviewed_")},
        "origin_source": raw.get("origin_source"), "origin_review_id": raw.get("origin_review_id"),
    }
    return canonical_sha256(material)


def _portfolio_review(dataset_key: str, source_name: str, row: Any) -> PortfolioReviewEvidence:
    destination = row.raw_evidence.get("destination_item_id") or row.raw_evidence.get("destination_internet_id") or row.raw_evidence.get("destination_lowes_item_id")
    return PortfolioReviewEvidence(
        review_id=row.review_key, dataset_key=dataset_key, brand_key=row.brand_name,
        category_key=row.category_name or "unclassified",
        product_key=f"product_sku:{row.canonical_product_sku_id}",
        sku_key=f"product_sku:{row.canonical_product_sku_id}", source_key=source_name,
        listing_key=f"{source_name.casefold().replace(' ', '-')}:{destination}",
        review_date=row.review_date, collected_at=row.collected_at,
        observation_date=row.collected_at.date() if row.collected_at else None,
        title=row.title, body=row.body, rating=row.rating, rating_scale=row.rating_scale,
        rating_evidence_type=row.rating_evidence_type,
        raw_evidence_reference=row.raw_evidence_reference,
        metadata={"external_review_id": row.external_review_id,
                  "identity_classification": row.raw_evidence.get("review_identity_classification")},
    )


def _empty_intelligence(dataset_key: str) -> dict[str, Any]:
    return {"dataset_key": dataset_key, "population": {"captured_review_count": 0},
            "sentiment_results": [], "theme_assignments": [], "calculated_metrics": [],
            "negative_drivers": [], "customer_language": [], "product_rankings": [],
            "signals": [], "evidence_sufficiency": {"status": "insufficient", "sample_size": 0}}


def _evidence_pairs(row: dict[str, Any]) -> list[tuple[str, str]]:
    candidates = (("evidence_path", "evidence_sha256"),
                  ("raw_evidence_path", "raw_evidence_sha256"),
                  ("structured_evidence_path", "structured_evidence_sha256"),
                  ("raw_path", "raw_sha256"), ("structured_path", "structured_sha256"))
    return [(path, digest) for path, digest in candidates if row.get(path) and row.get(digest)]


def _inside(path: Path, root: Path) -> bool:
    try:
        path.resolve().relative_to(root.resolve())
        return True
    except ValueError:
        return False


def _load_json(path: Path) -> dict[str, Any]:
    if not path.is_file():
        raise WeeklySourceProcessingError(f"required weekly artifact missing: {path}")
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise WeeklySourceProcessingError(f"expected JSON object: {path}")
    return value


def _write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False, default=str) + "\n", encoding="utf-8")
