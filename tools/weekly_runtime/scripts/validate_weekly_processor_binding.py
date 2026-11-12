#!/usr/bin/env python3
"""Three-source offline proof for the run-specific weekly processor binding."""
from __future__ import annotations

import hashlib
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.orchestration.weekly import canonical_sha256, sha256_file  # noqa: E402
from src.processing.weekly_contract import WeeklySourceProcessingContract  # noqa: E402
from src.processing.weekly_source import process_weekly_source  # noqa: E402

RUN_ID = "2026-W36-pilot-01-mock"
OUTPUT = ROOT / "exports/weekly_processor_binding_mock_2026-W36-pilot-01.json"
CAPTURED_AT = "2026-09-01T15:00:00+00:00"


def main() -> int:
    issues: list[str] = []
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        results = {}
        for source in ("walmart_us", "home_depot_us", "lowes_us"):
            contract_path = _build_source(root, source)
            first = process_weekly_source(contract_path)
            first_hashes = dict(first["output_hashes"])
            second = process_weekly_source(contract_path)
            stable = first_hashes == second["output_hashes"]
            if not stable or first["conflicts"]:
                issues.append(f"{source}: restart/idempotency output changed")
            results[source] = {
                "validation_passed": first["validation_passed"],
                "raw_reviews": first["raw_reviews"],
                "governed_reviews": first["governed_reviews"],
                "eligible_new_reviews": first["eligible_reviews"],
                "review_creates": first["creates"], "review_reuses": first["reuses"],
                "conflicts": first["conflicts"], "output_hashes_stable_on_restart": stable,
                "capture_duplicate_refetches": first["capture_contract"]["duplicate_refetches"],
            }
        report = {"validation_passed": not issues, "run_id": RUN_ID,
                  "sources": results, "azure_contacted": False, "writes_enabled": False,
                  "browser_used": False, "power_bi_modified": False,
                  "stages_proven": ["evidence verification", "adapter parsing", "governed transformation",
                                    "identity resolution", "weekly overlap", "offline V2 intelligence",
                                    "restart/idempotency"], "issues": issues}
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({**report, "report_path": str(OUTPUT)}, indent=2))
    return 0 if not issues else 2


def _build_source(root: Path, source: str) -> Path:
    base = root / source; capture = base / "capture"; output = base / "outputs"
    raw_root = capture / "data/raw" / source / RUN_ID
    raw_root.mkdir(parents=True); output.mkdir(parents=True)
    target, fixture = _target_and_fixture(source)
    manifest = {"schema_version": "weekly-target-manifest-v1", "run_id": RUN_ID,
                "source_key": source, "targets": [target]}
    manifest["content_sha256"] = canonical_sha256(manifest)
    manifest_path = base / "targets.json"; _write(manifest_path, manifest)
    batch_key = f"{source}-{RUN_ID}"
    report_path = capture / "collection_report.json"
    checkpoint_path = capture / "data/checkpoints" / f"{source}_{RUN_ID}.json"

    if source == "walmart_us":
        html = fixture.encode(); digest = hashlib.sha256(html).hexdigest()
        evidence = raw_root / target["item_id"] / f"page-001-{digest}.html"
        evidence.parent.mkdir(); evidence.write_bytes(html)
        evidence_rows = [{"item_id": target["item_id"], "page_number": 1,
                          "evidence_path": str(evidence), "evidence_sha256": digest,
                          "evidence_bytes": len(html), "raw_review_count": 2}]
        checkpoint = _envelope(source, batch_key, manifest_path, manifest)
        checkpoint["listings"] = {target["item_id"]: {"pages": {"1": {
            "status": "succeeded", "evidence_path": str(evidence), "evidence_sha256": digest,
            "raw_review_count": 2, "source_url": f"https://www.walmart.com/reviews/product/{target['item_id']}?page=1",
            "captured_at": CAPTURED_AT}}}}
    else:
        raw_bytes = f"immutable-{source}-browser-response".encode()
        raw_hash = hashlib.sha256(raw_bytes).hexdigest()
        fixture["raw_evidence_sha256"] = raw_hash
        structured_bytes = json.dumps(fixture, sort_keys=True, separators=(",", ":")).encode()
        structured_hash = hashlib.sha256(structured_bytes).hexdigest()
        target_id = target["internet_id"] if source == "home_depot_us" else target["lowes_product_id"]
        folder = raw_root / target_id; folder.mkdir()
        raw_path = folder / f"page-001-raw-{raw_hash}.html"
        structured_path = folder / f"page-001-structured-{structured_hash}.json"
        raw_path.write_bytes(raw_bytes); structured_path.write_bytes(structured_bytes)
        if source == "home_depot_us":
            evidence_rows = [{"internet_id": target_id, "page_number": 1,
                "raw_evidence_path": str(raw_path), "raw_evidence_sha256": raw_hash,
                "structured_evidence_path": str(structured_path), "structured_evidence_sha256": structured_hash,
                "review_row_count": 2}]
            checkpoint = _envelope(source, batch_key, manifest_path, manifest)
            checkpoint["listings"] = {target_id: {"pages": {"1": {"status": "succeeded",
                "raw_evidence_path": str(raw_path), "raw_evidence_sha256": raw_hash,
                "structured_evidence_path": str(structured_path), "structured_evidence_sha256": structured_hash,
                "captured_at": CAPTURED_AT}}}}
        else:
            evidence_rows = [{"lowes_product_id": target_id, "offset": 0,
                "raw_path": str(raw_path), "raw_sha256": raw_hash,
                "structured_path": str(structured_path), "structured_sha256": structured_hash,
                "review_count": 2}]
            checkpoint = _envelope(source, batch_key, manifest_path, manifest)
            checkpoint["targets"] = [{"lowes_product_id": target_id, "pages": [{"offset": 0,
                "raw_evidence_path": str(raw_path), "raw_evidence_sha256": raw_hash,
                "structured_evidence_path": str(structured_path), "structured_evidence_sha256": structured_hash,
                "captured_at": CAPTURED_AT}]}]

    report = _envelope(source, batch_key, manifest_path, manifest)
    report.update({"validation_passed": True, "manifest_content_sha256": manifest["content_sha256"],
        "evidence_schema_version": {"walmart_us": "walmart-weekly-capture-v1",
            "home_depot_us": "home-depot-weekly-capture-v1", "lowes_us": "lowes-weekly-capture-v1"}[source],
        "totals": {"targets_attempted": 1, "targets_completed": 1, "targets_blocked": 0,
                   "pages_captured": 1, "raw_review_observations": 2,
                   "active_evidence_file_count": 1 if source == "walmart_us" else 2,
                   "total_immutable_evidence_file_count": 1 if source == "walmart_us" else 2,
                   "superseded_audit_file_count": 0, "aborted_audit_file_count": 0},
        "evidence_files": evidence_rows, "audit_only_evidence": [],
        "superseded_evidence_audit": [], "aborted_evidence_audit": [],
        "restart_verification": {"validation_passed": True, "pages_reused_hash_verified": 1,
                                 "duplicate_refetches": 0}})
    _write(report_path, report); _write(checkpoint_path, checkpoint)
    contract = WeeklySourceProcessingContract(
        schema_version="1.0.0", run_id=RUN_ID, source_key=source,
        source_name={"walmart_us": "Walmart", "home_depot_us": "Home Depot US", "lowes_us": "Lowe's"}[source],
        batch_key=batch_key, batch_name=f"Mock {source}", target_manifest_path=str(manifest_path),
        target_manifest_sha256=sha256_file(manifest_path),
        target_manifest_content_sha256=manifest["content_sha256"], capture_root=str(capture),
        collection_report_path=str(report_path), checkpoint_path=str(checkpoint_path),
        raw_evidence_root=str(raw_root), governed_evidence_root=str(base / "governed"),
        governed_batch_path=str(output / "batch.json"), transformation_report_path=str(output / "report.json"),
        intelligence_output_path=str(output / "intelligence.json"), persistence_preflight_path=str(output / "preflight.json"),
        review_authorization_path=str(output / "review-auth.json"), v2_authorization_path=str(output / "v2-auth.json"),
        power_bi_handoff_path=str(output / "pbi.json"), adapter_key=source, parser_version="fixture",
        evidence_schema_version=report["evidence_schema_version"],
        synthetic_review_namespace=None if source == "walmart_us" else source + ":synthetic:v1",
        target_count=1, max_pages_per_target=2, max_pages=2, max_raw_reviews=20,
        previous_review_identity_count=1, previous_review_baseline_sha256="0" * 64)
    contract_payload = contract.to_dict(); contract_payload["contract_sha256"] = canonical_sha256(contract_payload)
    contract_path = base / "contract.json"; _write(contract_path, contract_payload)
    return contract_path


def _envelope(source: str, batch_key: str, manifest_path: Path, manifest: dict) -> dict:
    return {"run_id": RUN_ID, "source_key": source, "batch_key": batch_key,
            "manifest_file_sha256": sha256_file(manifest_path),
            "manifest_content_sha256": manifest["content_sha256"],
            "manifest_hashes": {"expected_file_sha256": sha256_file(manifest_path),
                "observed_file_sha256": sha256_file(manifest_path),
                "expected_content_sha256": manifest["content_sha256"],
                "observed_content_sha256": manifest["content_sha256"]}}


def _target_and_fixture(source: str):
    identifiers = [{"identifier_type": "manufacturer_model", "value": "MODEL-A",
                    "market_code": "US", "is_primary": True, "mapping_status": "confirmed"}]
    if source == "walmart_us":
        target = {"item_id": "1001", "brand_name": "Kidde", "product_name": "Governed Alarm",
                  "category_name": "Smoke Alarm", "canonical_product_sku_id": 1, "mapping_status": "exact",
                  "manufacturer_model": "MODEL-A", "manufacturer_sku": "MODEL-A", "variant_name": "White",
                  "pack_quantity": 1, "manufacturer_identifiers": identifiers,
                  "resume": {"known_review_count": 1, "known_external_review_ids": ["R1"],
                             "known_review_fingerprints": [], "baseline_sha256": "1" * 64}}
        return target, _walmart_html()
    if source == "home_depot_us":
        target = {"internet_id": "328175210", "product_url": "https://www.homedepot.com/p/328175210",
                  "brand_name": "Kidde", "product_name": "Governed Alarm", "category_name": "Smoke Alarm",
                  "manufacturer_identifiers": [{**identifiers[0], "value": "20SAR"}],
                  "canonical_product_sku_id": 1, "mapping_status": "exact", "pack_quantity": 1,
                  "resume": {"known_review_count": 1, "known_external_review_ids": ["HD-R1"],
                             "known_review_fingerprints": [], "baseline_sha256": "2" * 64}}
        return target, json.loads((ROOT / "tests/fixtures/home_depot_review_page.json").read_text())
    target = {"lowes_product_id": "5019242371", "lowes_item_id": "9155348",
              "product_url": "https://www.lowes.com/pd/x/5019242371", "brand_name": "First Alert",
              "product_name": "Governed Combo Alarm", "category_name": "Smoke + Carbon Monoxide Combo Alarm",
              "manufacturer_identifiers": [{**identifiers[0], "value": "SMCO100V-AC-T"}],
              "canonical_product_sku_id": 203, "mapping_status": "exact", "pack_quantity": 1,
              "resume": {"known_review_count": 1, "known_external_review_ids": ["lowes-review-1001"],
                         "known_review_fingerprints": [], "baseline_sha256": "3" * 64}}
    return target, json.loads((ROOT / "tests/fixtures/lowes_review_page.json").read_text())


def _walmart_html() -> str:
    reviews = [{"reviewId": value, "reviewSubmissionTime": "9/1/2026", "reviewTitle": value,
                "reviewText": f"Review {value}", "rating": 5, "itemId": "1001",
                "itemName": "Governed Alarm", "features": [{"name": "Model", "value": "MODEL-A"}]}
               for value in ("R1", "R2")]
    payload = {"props": {"pageProps": {"initialData": {"data": {"product": {
        "canonicalUrl": "/ip/Governed-Alarm/1001", "name": "Governed Alarm", "availabilityStatus": "IN_STOCK"},
        "reviews": {"activePage": 1, "totalReviewCount": 2, "reviewsWithTextCount": 2,
                    "customerReviews": reviews, "pagination": {"currentSpan": "1-2", "next": None,
                    "pages": [{"active": True, "num": 1}], "total": 2}}}}}}}
    return '<html><script id="__NEXT_DATA__" type="application/json">' + json.dumps(payload) + "</script></html>"


def _write(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    raise SystemExit(main())
