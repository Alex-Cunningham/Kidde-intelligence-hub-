from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any

from src.orchestration.weekly import canonical_sha256, sha256_file
from src.processing.weekly_contract import WeeklySourceProcessingContract


def review_source(contract: WeeklySourceProcessingContract, *, target_scope: str | None = None,
                  governed_variant_rejection: bool = False) -> dict[str, Any]:
    findings: list[dict[str, Any]] = []
    variant_exceptions: list[dict[str, Any]] = []

    def finding(code: str, disposition: str, artifact: Path, detail: str) -> None:
        findings.append({"code": code, "disposition": disposition,
                         "artifact": str(artifact.resolve()), "detail": detail})

    required = (contract.manifest_path, contract.report_path, contract.checkpoint)
    for path in required:
        if not path.is_file():
            finding("MISSING_ARTIFACT", "NO-GO", path, "required artifact does not exist")
    if findings:
        return _result(contract, findings, {})
    manifest = json.loads(contract.manifest_path.read_text())
    report = json.loads(contract.report_path.read_text())
    checkpoint = json.loads(contract.checkpoint.read_text())
    if sha256_file(contract.manifest_path) != contract.target_manifest_sha256:
        finding("MANIFEST_HASH_MISMATCH", "NO-GO", contract.manifest_path, "manifest file hash changed after contract lock")
    if (manifest.get("content_sha256") != contract.target_manifest_content_sha256 or
            canonical_sha256({key: value for key, value in manifest.items() if key != "content_sha256"})
            != contract.target_manifest_content_sha256):
        finding("MANIFEST_CONTENT_MISMATCH", "NO-GO", contract.manifest_path, "governed manifest content hash differs from contract")
    if manifest.get("run_id") and manifest["run_id"] != contract.run_id:
        finding("MANIFEST_RUN_SCOPE", "NO-GO", contract.manifest_path, "manifest run differs from contract")
    if manifest.get("source_key") and manifest["source_key"] != contract.source_key:
        finding("MANIFEST_SOURCE_SCOPE", "NO-GO", contract.manifest_path, "manifest source differs from contract")
    if report.get("run_id") != contract.run_id or report.get("source_key") != contract.source_key:
        finding("REPORT_SCOPE", "NO-GO", contract.report_path, "collection report run or source differs from contract")
    totals = report.get("totals", {})
    if int(totals.get("targets_attempted", -1)) > contract.target_count:
        finding("UNAUTHORIZED_TARGET", "NO-GO", contract.report_path, "collector attempted more targets than authorized")
    if int(totals.get("pages_captured", -1)) > contract.max_pages:
        finding("PAGE_LIMIT", "NO-GO", contract.report_path, "collector exceeded page limit")
    if int(totals.get("raw_review_observations", -1)) > contract.max_raw_reviews:
        finding("REVIEW_LIMIT", "NO-GO", contract.report_path, "collector exceeded raw-review limit")
    if int(totals.get("targets_blocked", 0)):
        finding("PARTIAL_SOURCE", "NEEDS HUMAN REVIEW", contract.report_path,
                f"{totals['targets_blocked']} target(s) did not complete")
    authorized_field = {"walmart_us": "item_id", "home_depot_us": "internet_id",
                        "lowes_us": "lowes_product_id"}[contract.source_key]
    authorized = {str(row[authorized_field]): row for row in manifest["targets"]}
    if len(authorized) != contract.target_count:
        finding("TARGET_SCOPE", "NO-GO", contract.manifest_path, "target count or identity differs from contract")
    if target_scope is not None:
        if target_scope not in authorized:
            finding("TARGET_NOT_AUTHORIZED", "NO-GO", contract.manifest_path, f"target {target_scope} is absent")
        if int(totals.get("targets_completed", -1)) != 1:
            finding("TARGET_INCOMPLETE", "NO-GO", contract.report_path, "partial report must complete exactly one target")
    seen_pages: set[tuple[str, int]] = set()
    identities: dict[str, tuple[str, Path]] = {}
    synthetic_material: dict[str, str] = {}
    fingerprints: dict[str, Path] = {}
    inspected_structured: set[Path] = set()
    for row in report.get("evidence_files", []):
        target = str(row.get(authorized_field) or "")
        page = int(row.get("page_number", row.get("offset", 0)))
        if target not in authorized:
            finding("UNAUTHORIZED_EVIDENCE", "NO-GO", contract.report_path,
                f"evidence references target {target}")
        if target_scope is not None and target != target_scope:
            finding("EXTRA_TARGET", "NO-GO", contract.report_path,
                    f"partial report contains extra target {target}")
        if (target, page) in seen_pages:
            finding("DUPLICATE_PAGE", "NO-GO", contract.report_path,
                    f"duplicate evidence row for {target}/{page}")
        seen_pages.add((target, page))
        for path_name, hash_name in _pairs(row):
            path = Path(str(row[path_name]))
            if not path.is_file():
                finding("MISSING_EVIDENCE", "NO-GO", path, "evidence file is missing")
                continue
            if sha256_file(path) != str(row[hash_name]):
                finding("EVIDENCE_HASH_MISMATCH", "NO-GO", path, "evidence file does not match its recorded SHA-256")
            if path_name in {"structured_evidence_path", "structured_path"} and path not in inspected_structured:
                inspected_structured.add(path)
                _inspect_structured(path, target, authorized.get(target), identities, synthetic_material,
                                    fingerprints, finding, variant_exceptions,
                                    (target_scope is not None or governed_variant_rejection)
                                    and contract.source_key == "home_depot_us")
    if target_scope is not None and not any(owner == target_scope for owner, _ in seen_pages):
        finding("MISSING_TARGET_EVIDENCE", "NO-GO", contract.report_path,
                f"partial report has no evidence for {target_scope}")
    for target in authorized:
        pages = sorted(page for owner, page in seen_pages if owner == target)
        if pages and pages != list(range(pages[0], pages[-1] + 1)):
            finding("MISSING_PAGE", "NO-GO", contract.report_path,
                    f"target {target} has a gap in captured page sequence")
        if pages and pages[0] not in {0, 1}:
            finding("MISSING_FIRST_PAGE", "NO-GO", contract.report_path,
                    f"target {target} has no first page")
    for row in report.get("pagination_stops", []):
        if row.get("continuation") is not None:
            finding("UNFINISHED_PAGINATION", "NEEDS HUMAN REVIEW", contract.report_path,
                    f"target {row.get('target_id')} exposes continuation {row['continuation']} but collection stopped")
    if not report.get("restart_verification", {}).get("validation_passed"):
        finding("CHECKPOINT_INCONSISTENT", "NO-GO", contract.report_path, "restart verification did not pass")
    if int(report.get("restart_verification", {}).get("duplicate_refetches", -1)) != 0:
        finding("DUPLICATE_REFETCH", "NO-GO", contract.report_path, "completed evidence was fetched again")
    if checkpoint.get("run_id") != contract.run_id or checkpoint.get("batch_key") != contract.batch_key:
        finding("CHECKPOINT_SCOPE", "NO-GO", contract.checkpoint, "checkpoint run or batch identity differs from contract")
    metrics = {"authorized_targets": len(authorized), "evidence_pages": len(seen_pages),
               "review_identities": len(identities), "synthetic_identities": len(synthetic_material),
               "review_fingerprints": len(fingerprints),
               "source_coverage": len({owner for owner, _ in seen_pages}),
               "findings": len(findings)}
    result = _result(contract, findings, metrics)
    result["target_id"] = target_scope
    result["variant_exceptions"] = variant_exceptions
    return result


def review_run(contracts: list[WeeklySourceProcessingContract], output: Path) -> dict[str, Any]:
    sources = {contract.source_key: review_source(contract) for contract in contracts}
    dispositions = {row["disposition"] for row in sources.values()}
    disposition = "NO-GO" if "NO-GO" in dispositions else (
        "NEEDS HUMAN REVIEW" if "NEEDS HUMAN REVIEW" in dispositions else "GO"
    )
    payload = {"schema_version": "1.0.0", "disposition": disposition,
               "decision_code": {"GO": "GO", "NO-GO": "NO_GO",
                                 "NEEDS HUMAN REVIEW": "NEEDS_HUMAN_REVIEW"}[disposition],
               "sources": sources, "production_write_executed": False}
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n")
    return payload


def _pairs(row: dict[str, Any]) -> list[tuple[str, str]]:
    options = (("evidence_path", "evidence_sha256"),
               ("raw_evidence_path", "raw_evidence_sha256"),
               ("structured_evidence_path", "structured_evidence_sha256"),
               ("raw_path", "raw_sha256"), ("structured_path", "structured_sha256"))
    return [(path, digest) for path, digest in options if row.get(path)]


def _inspect_structured(path: Path, target: str, target_row: dict[str, Any] | None,
                        identities: dict[str, tuple[str, Path]], synthetic: dict[str, str],
                        fingerprints: dict[str, Path], finding: Any,
                        variant_exceptions: list[dict[str, Any]], target_qa: bool) -> None:
    try:
        payload = json.loads(path.read_text())
    except (OSError, json.JSONDecodeError) as exc:
        finding("INVALID_STRUCTURED_EVIDENCE", "NO-GO", path, str(exc))
        return
    observed = payload.get("internet_id") or payload.get("lowes_product_id")
    if observed and str(observed) != target:
        finding("LISTING_IDENTITY", "NO-GO", path, f"observed listing {observed} differs from target {target}")
    if target_row:
        listing = payload.get("listing") or {}
        identity_evidence = payload.get("identity_evidence")
        if identity_evidence is not None and not all(identity_evidence.get(name) for name in
                ("url_target_observed", "brand_observed", "model_observed")):
            finding("LISTING_IDENTITY_UNVERIFIED", "NEEDS HUMAN REVIEW", path,
                    "rendered URL, brand, or governed model was not independently observed")
        expected_model = target_row.get("manufacturer_model")
        observed_model = listing.get("model_number")
        if expected_model and observed_model and str(expected_model).casefold() != str(observed_model).casefold():
            finding("PRODUCT_IDENTITY", "NEEDS HUMAN REVIEW", path,
                    f"listing model {observed_model} differs from governed model {expected_model}")
    for review in payload.get("reviews", []):
        fingerprint = hashlib.sha256(json.dumps({key: review.get(key) for key in
            ("review_date", "rating", "title", "body", "reviewer_display_name")}, sort_keys=True).encode()).hexdigest()
        if fingerprint in fingerprints and fingerprints[fingerprint] != path:
            finding("DUPLICATE_FINGERPRINT", "NEEDS HUMAN REVIEW", path,
                    f"review fingerprint repeats in {fingerprints[fingerprint]}")
        fingerprints[fingerprint] = path
        native = review.get("native_review_id")
        if native:
            material = hashlib.sha256(json.dumps(review, sort_keys=True).encode()).hexdigest()
            prior = identities.get(str(native))
            if prior and prior[0] != material:
                finding("DUPLICATE_ID_CONFLICT", "NO-GO", path,
                        f"native review ID {native} has conflicting material; first seen in {prior[1]}")
            identities[str(native)] = (material, path)
        else:
            stable = {name: review.get(name) for name in (
                "review_date", "rating", "title", "body", "reviewer_display_name",
                "reviewed_product_name", "reviewed_model", "origin_source", "origin_review_id"
            )}
            identity = hashlib.sha256(json.dumps(stable, sort_keys=True).encode()).hexdigest()
            material = hashlib.sha256(json.dumps(review, sort_keys=True).encode()).hexdigest()
            prior = synthetic.get(identity)
            if prior and prior != material:
                finding("SYNTHETIC_ID_COLLISION", "NO-GO", path,
                        f"synthetic identity collision on target {target}")
            synthetic[identity] = material
        reviewed_target = review.get("reviewed_internet_id") or review.get("reviewed_lowes_product_id")
        reviewed_pack = review.get("reviewed_pack_quantity")
        destination_pack = target_row.get("pack_quantity") if target_row else None
        disclosure = " ".join(str(review.get(name) or "") for name in ("reviewed_product_name", "body"))
        disclosed_packs = {int(value) for value in re.findall(r"\b([2-9]|1[0-9])\s*[- ]pack\b", disclosure, re.I)}
        if target_qa and disclosed_packs and (reviewed_pack is None or int(reviewed_pack) not in disclosed_packs):
            finding("REVIEWED_VARIANT_DISCLOSURE_UNMAPPED", "NO-GO", path,
                    f"explicit pack disclosure {sorted(disclosed_packs)} is not represented by reviewed_pack_quantity")
        variant_differs = ((reviewed_target and str(reviewed_target) != target) or
                           (reviewed_pack is not None and destination_pack is not None and
                            int(reviewed_pack) != int(destination_pack)))
        if variant_differs and target_qa and target_row:
            try:
                from src.collectors.home_depot_reviews import HomeDepotReviewObservation
                from src.processing.home_depot_wave1 import classify_review
                from src.weekly_agents.collection import _target
                classification = classify_review(_target("home_depot_us", target_row),
                                                 HomeDepotReviewObservation.model_validate(review))
                if classification[0] != "rejected_cross_variant":
                    raise ValueError("reviewed variant was not rejected by governed mapping")
                variant_exceptions.append({"artifact": str(path.resolve()),
                    "native_review_id": review.get("native_review_id"),
                    "reviewed_internet_id": reviewed_target,
                    "reviewed_pack_quantity": reviewed_pack,
                    "mapping": classification[0]})
            except (ValueError, TypeError) as exc:
                finding("UNRESOLVED_CROSS_VARIANT", "NO-GO", path, str(exc))
        elif variant_differs:
            finding("CROSS_VARIANT_EVIDENCE", "NEEDS HUMAN REVIEW", path,
                    f"reviewed identity {reviewed_target or reviewed_pack} differs from destination {target}")


def _result(contract: WeeklySourceProcessingContract, findings: list[dict[str, Any]],
            metrics: dict[str, Any]) -> dict[str, Any]:
    dispositions = {row["disposition"] for row in findings}
    disposition = "NO-GO" if "NO-GO" in dispositions else (
        "NEEDS HUMAN REVIEW" if "NEEDS HUMAN REVIEW" in dispositions else "GO"
    )
    return {"source_key": contract.source_key, "disposition": disposition,
            "decision_code": {"GO": "GO", "NO-GO": "NO_GO",
                              "NEEDS HUMAN REVIEW": "NEEDS_HUMAN_REVIEW"}[disposition],
            "metrics": metrics, "findings": findings}
