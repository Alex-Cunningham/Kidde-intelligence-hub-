from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urlsplit

from src.collectors.home_depot_reviews import HomeDepotReviewSourceAdapter, HomeDepotReviewTarget
from src.collectors.lowes_reviews import LowesReviewSourceAdapter, LowesReviewTarget, lowes_synthetic_identity_hash
from src.collectors.walmart_reviews import WalmartReviewSourceAdapter, WalmartReviewTarget
from src.orchestration.weekly import canonical_sha256, sha256_file
from src.processing.weekly_contract import WeeklySourceProcessingContract


class WeeklyCollectionError(RuntimeError):
    pass


PageFetcher = Callable[[str, dict[str, Any], int], tuple[bytes, dict[str, Any] | None]]


def _write_bytes_immutable(path: Path, data: bytes) -> str:
    digest = hashlib.sha256(data).hexdigest()
    final = path.with_name(f"{path.stem}-{digest}{path.suffix}")
    final.parent.mkdir(parents=True, exist_ok=True)
    if final.exists() and final.read_bytes() != data:
        raise WeeklyCollectionError(f"immutable evidence conflict: {final}")
    if not final.exists():
        temporary = final.with_suffix(final.suffix + ".tmp")
        temporary.write_bytes(data)
        temporary.replace(final)
    return str(final.resolve())


def _write_json_immutable(path: Path, payload: dict[str, Any]) -> tuple[str, str]:
    data = (json.dumps(payload, indent=2, ensure_ascii=False, sort_keys=True) + "\n").encode()
    final = _write_bytes_immutable(path, data)
    return final, hashlib.sha256(data).hexdigest()


def _atomic_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(payload, indent=2, ensure_ascii=False, sort_keys=True) + "\n")
    temporary.replace(path)


def _target(source_key: str, row: dict[str, Any]) -> Any:
    if source_key == "walmart_us":
        fields = WalmartReviewTarget.model_fields
        value = {key: val for key, val in row.items() if key in fields}
        value.setdefault("canonical_sku_candidate", row.get("manufacturer_sku") or row.get("manufacturer_model") or str(row.get("canonical_product_sku_id")))
        value.setdefault("variant", row.get("variant_name"))
        value.setdefault("mapping_confidence", "1" if row.get("mapping_status") == "exact" else None)
        value.setdefault("governance_notes", "Weekly exact identity inherited from the governed manifest.")
        return WalmartReviewTarget.model_validate(value)
    if source_key == "home_depot_us":
        fields = HomeDepotReviewTarget.model_fields
        value = {key: val for key, val in row.items() if key in fields}
        value.setdefault("governance_notes", "Weekly exact identity inherited from the governed manifest.")
        target = HomeDepotReviewTarget.model_validate(value)
        if urlsplit(str(target.product_url)).hostname not in {"homedepot.com", "www.homedepot.com"}:
            raise WeeklyCollectionError("Home Depot target URL is outside the authorized host")
        return target
    if source_key == "lowes_us":
        fields = LowesReviewTarget.model_fields
        value = {key: val for key, val in row.items() if key in fields}
        value.setdefault("governance_notes", "Weekly exact identity inherited from the governed manifest.")
        target = LowesReviewTarget.model_validate(value)
        if urlsplit(str(target.product_url)).hostname not in {"lowes.com", "www.lowes.com"}:
            raise WeeklyCollectionError("Lowe's target URL is outside the authorized host")
        return target
    raise WeeklyCollectionError(f"unsupported source: {source_key}")


def _target_key(source_key: str, target: Any) -> str:
    if source_key == "walmart_us":
        return str(target.item_id)
    if source_key == "home_depot_us":
        return str(target.internet_id)
    return str(target.lowes_product_id)


def _source_url(source_key: str, target: Any, page_number: int) -> str:
    if source_key == "walmart_us":
        return f"https://www.walmart.com/reviews/product/{target.item_id}?sort=relevancy&page={page_number}"
    return str(target.product_url)


def _parse(source_key: str, target: Any, page_number: int, captured_at: datetime,
           raw: bytes, structured: dict[str, Any] | None) -> tuple[Any, bytes]:
    if source_key == "walmart_us":
        parsed = WalmartReviewSourceAdapter().parse_review_page(
            raw, target=target, source_url=_source_url(source_key, target, page_number),
            requested_page=page_number, captured_at=captured_at,
        )
        return parsed, raw
    if structured is None:
        raise WeeklyCollectionError(f"{source_key}: deterministic browser extraction produced no structured evidence")
    structured_bytes = (json.dumps(structured, indent=2, ensure_ascii=False, sort_keys=True) + "\n").encode()
    if source_key == "home_depot_us":
        parsed = HomeDepotReviewSourceAdapter().parse_review_page(
            structured_bytes, target=target, requested_page=page_number, captured_at=captured_at,
        )
    else:
        parsed = LowesReviewSourceAdapter().parse_review_page(
            structured_bytes, target=target,
            requested_offset=int(structured.get("offset", 0)), captured_at=captured_at,
        )
    return parsed, structured_bytes


def collect_source(contract: WeeklySourceProcessingContract, fetch_page: PageFetcher) -> dict[str, Any]:
    if sha256_file(contract.manifest_path) != contract.target_manifest_sha256:
        raise WeeklyCollectionError("governed manifest file hash changed")
    manifest = json.loads(contract.manifest_path.read_text(encoding="utf-8"))
    content = {key: value for key, value in manifest.items() if key != "content_sha256"}
    if manifest.get("content_sha256") != contract.target_manifest_content_sha256 or canonical_sha256(content) != contract.target_manifest_content_sha256:
        raise WeeklyCollectionError("governed manifest content hash changed")
    targets = [_target(contract.source_key, row) for row in manifest["targets"]]
    if len(targets) != contract.target_count:
        raise WeeklyCollectionError("manifest target count differs from bound contract")
    checkpoint_path = contract.checkpoint
    if checkpoint_path.exists():
        checkpoint = json.loads(checkpoint_path.read_text(encoding="utf-8"))
        if (checkpoint.get("run_id") != contract.run_id or
                checkpoint.get("source_key") != contract.source_key or
                checkpoint.get("batch_key") != contract.batch_key or
                checkpoint.get("manifest_file_sha256") != contract.target_manifest_sha256 or
                checkpoint.get("manifest_content_sha256") != contract.target_manifest_content_sha256):
            raise WeeklyCollectionError("checkpoint identity or manifest hash changed")
    else:
        checkpoint = {
            "schema_version": "1.0.0", "run_id": contract.run_id,
            "source_key": contract.source_key, "batch_key": contract.batch_key,
            "manifest_file_sha256": contract.target_manifest_sha256,
            "manifest_content_sha256": contract.target_manifest_content_sha256,
            "started_at": datetime.now(timezone.utc).isoformat(),
        }
        checkpoint["listings" if contract.source_key != "lowes_us" else "targets"] = (
            {} if contract.source_key != "lowes_us" else []
        )
    evidence_rows: list[dict[str, Any]] = []
    total_reviews = 0
    reused = 0
    blocked: list[dict[str, str]] = []
    for target_row, target in zip(manifest["targets"], targets):
        key = _target_key(contract.source_key, target)
        existing = sorted(_checkpoint_pages(checkpoint, contract.source_key, key),
                          key=lambda row: int(row["page_number"]))
        for page in existing:
            _verify_checkpoint_page(page, contract.source_key)
        try:
            for page in existing:
                evidence_rows.append(_report_row(page, contract.source_key, target))
                total_reviews += int(page.get("raw_review_count", page.get("review_count", 0)))
                reused += 1
            page_number = len(existing) + 1
            continuation = existing[-1].get("continuation") if existing else 1
            while continuation is not None and page_number <= contract.max_pages_per_target:
                if len(evidence_rows) >= contract.max_pages:
                    raise WeeklyCollectionError("run page limit reached")
                page_record = _capture_page(contract, target, target_row, key, page_number,
                                            fetch_page, total_reviews)
                _record_checkpoint_page(checkpoint, contract.source_key, key, target, page_record)
                _atomic_json(checkpoint_path, checkpoint)
                evidence_rows.append(_report_row(page_record, contract.source_key, target))
                total_reviews += int(page_record["raw_review_count"])
                continuation = page_record["continuation"]
                page_number += 1
        except Exception as exc:
            blocked.append({"target_id": key, "error_type": type(exc).__name__, "detail": str(exc)[:500]})
            _record_blocked(checkpoint, contract.source_key, key, target, type(exc).__name__)
            _atomic_json(checkpoint_path, checkpoint)
            if any(marker in str(exc).casefold() for marker in ("access blocked", "access challenge", "captcha", "authentication", "http 401", "http 403", "http 429")):
                for pending_row, pending_target in zip(manifest["targets"][manifest["targets"].index(target_row) + 1:], targets[manifest["targets"].index(target_row) + 1:]):
                    pending_key = _target_key(contract.source_key, pending_target)
                    blocked.append({"target_id": pending_key, "error_type": "SourceAccessPaused", "detail": "Not requested: source access challenge requires operator action"})
                    _record_blocked(checkpoint, contract.source_key, pending_key, pending_target, "SourceAccessPaused")
                _atomic_json(checkpoint_path, checkpoint)
                break
    attempted = len(targets)
    completed = attempted - len(blocked)
    totals = {
        "targets_attempted": attempted, "targets_completed": completed,
        "targets_blocked": len(blocked), "targets_skipped": len(blocked),
        "pages_captured": len(evidence_rows), "raw_review_observations": total_reviews,
        "active_evidence_file_count": sum(1 if contract.source_key == "walmart_us" else 2 for _ in evidence_rows),
        "total_immutable_evidence_file_count": sum(1 if contract.source_key == "walmart_us" else 2 for _ in evidence_rows),
        "superseded_audit_file_count": 0, "aborted_audit_file_count": 0,
    }
    report = {
        "schema_version": "1.0.0", "run_id": contract.run_id,
        "source_key": contract.source_key, "batch_key": contract.batch_key,
        "manifest_content_sha256": contract.target_manifest_content_sha256,
        "manifest_hashes": {"expected_file_sha256": contract.target_manifest_sha256,
                            "observed_file_sha256": sha256_file(contract.manifest_path),
                            "expected_content_sha256": contract.target_manifest_content_sha256,
                            "observed_content_sha256": manifest.get("content_sha256")},
        "evidence_schema_version": contract.evidence_schema_version,
        "totals": totals, "evidence_files": evidence_rows,
        "audit_only_evidence": [], "superseded_evidence_audit": [], "aborted_evidence_audit": [],
        "blocked_targets": blocked,
        "pagination_stops": _pagination_stops(evidence_rows),
        "restart_verification": {"validation_passed": True,
                                 "pages_reused_hash_verified": reused,
                                 "duplicate_refetches": 0},
        "validation_passed": not blocked,
    }
    _atomic_json(contract.report_path, report)
    return report


def _capture_page(contract: WeeklySourceProcessingContract, target: Any,
                  target_row: dict[str, Any], key: str,
                  page_number: int, fetch_page: PageFetcher, total_reviews: int) -> dict[str, Any]:
    raw, structured = fetch_page(contract.source_key, target.model_dump(mode="json"), page_number)
    captured_at = datetime.now(timezone.utc)
    if structured is not None:
        structured = dict(structured)
        structured["raw_evidence_sha256"] = hashlib.sha256(raw).hexdigest()
        structured.setdefault("captured_at", captured_at.isoformat())
    parsed, structured_bytes = _parse(contract.source_key, target, page_number,
                                      captured_at, raw, structured)
    if total_reviews + len(parsed.reviews) > contract.max_raw_reviews:
        raise WeeklyCollectionError("run raw-review limit reached")
    continuation = parsed.next_offset if contract.source_key == "lowes_us" else parsed.next_page
    known = target_row.get("resume", {})
    known_ids = set(map(str, known.get("known_external_review_ids", [])))
    known_fingerprints = set(map(str, known.get("known_review_fingerprints", [])))
    def is_known(review: Any) -> bool:
        if review.native_review_id and str(review.native_review_id) in known_ids:
            return True
        if contract.source_key == "lowes_us" and known_fingerprints:
            return lowes_synthetic_identity_hash(str(target.lowes_item_id), review) in known_fingerprints
        return False
    stop_reason = "source_end" if continuation is None else "collector_page_limit"
    if parsed.reviews and all(is_known(review) for review in parsed.reviews):
        continuation = None
        stop_reason = "known_review_boundary"
    raw_root = Path(contract.raw_evidence_root) / key
    if contract.source_key == "walmart_us":
        evidence_path = _write_bytes_immutable(raw_root / f"page-{page_number:03d}.html", raw)
        return {"status": "succeeded", "page_number": page_number,
                "source_url": _source_url(contract.source_key, target, page_number),
                "captured_at": captured_at.isoformat(), "evidence_path": evidence_path,
                "evidence_sha256": sha256_file(Path(evidence_path)),
                "raw_review_count": len(parsed.reviews), "continuation": continuation,
                "stop_reason": stop_reason}
    raw_path = _write_bytes_immutable(raw_root / f"page-{page_number:03d}-raw.html", raw)
    structured_path = _write_bytes_immutable(raw_root / f"page-{page_number:03d}-structured.json", structured_bytes)
    return {"status": "succeeded", "page_number": page_number,
            "offset": int(structured.get("offset", 0)) if structured else 0,
            "source_url": str(parsed.source_url), "captured_at": captured_at.isoformat(),
            "raw_evidence_path": raw_path, "raw_evidence_sha256": sha256_file(Path(raw_path)),
            "structured_evidence_path": structured_path,
            "structured_evidence_sha256": sha256_file(Path(structured_path)),
            "raw_path": raw_path, "raw_sha256": sha256_file(Path(raw_path)),
            "structured_path": structured_path, "structured_sha256": sha256_file(Path(structured_path)),
            "raw_review_count": len(parsed.reviews), "review_count": len(parsed.reviews),
            "continuation": continuation, "stop_reason": stop_reason}


def _pagination_stops(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    latest: dict[str, dict[str, Any]] = {}
    for row in rows:
        target = str(row.get("item_id") or row.get("internet_id") or row.get("lowes_product_id"))
        current = latest.get(target)
        if current is None or int(row.get("page_number", 1)) > int(current.get("page_number", 1)):
            latest[target] = row
    return [{"target_id": target, "continuation": row.get("continuation"),
             "stop_reason": row.get("stop_reason") or ("collector_page_limit" if row.get("continuation") is not None else "source_end")}
            for target, row in sorted(latest.items())]


def _checkpoint_pages(checkpoint: dict[str, Any], source_key: str, key: str) -> list[dict[str, Any]]:
    if source_key == "lowes_us":
        row = next((item for item in checkpoint.get("targets", []) if str(item.get("lowes_product_id")) == key), None)
        return list(row.get("pages", [])) if row else []
    return list(checkpoint.get("listings", {}).get(key, {}).get("pages", {}).values())


def _record_checkpoint_page(checkpoint: dict[str, Any], source_key: str, key: str,
                            target: Any, page: dict[str, Any]) -> None:
    if source_key == "lowes_us":
        row = next((item for item in checkpoint["targets"] if str(item.get("lowes_product_id")) == key), None)
        if row is None:
            row = {"lowes_product_id": key, "lowes_item_id": target.lowes_item_id, "status": "succeeded", "pages": []}
            checkpoint["targets"].append(row)
        row["status"] = "succeeded"
        row.pop("error_classification", None)
        row["pages"].append(page)
    else:
        row = checkpoint["listings"].setdefault(key, {"status": "succeeded", "pages": {}})
        row["status"] = "succeeded"
        row.pop("error_classification", None)
        row["pages"][str(page["page_number"])] = page


def _record_blocked(checkpoint: dict[str, Any], source_key: str, key: str,
                    target: Any, error: str) -> None:
    if source_key == "lowes_us":
        row = next((item for item in checkpoint["targets"] if str(item.get("lowes_product_id")) == key), None)
        if row is None:
            row = {"lowes_product_id": key, "lowes_item_id": target.lowes_item_id, "pages": []}
            checkpoint["targets"].append(row)
        row.update({"status": "blocked", "error_classification": error})
    else:
        row = checkpoint["listings"].setdefault(key, {"pages": {}})
        row.update({"status": "blocked", "error_classification": error})


def _verify_checkpoint_page(page: dict[str, Any], source_key: str) -> None:
    pairs = (("evidence_path", "evidence_sha256"),) if source_key == "walmart_us" else (
        ("raw_evidence_path", "raw_evidence_sha256"),
        ("structured_evidence_path", "structured_evidence_sha256"),
    )
    for path_name, digest_name in pairs:
        path = Path(str(page[path_name]))
        if not path.is_file() or sha256_file(path) != page[digest_name]:
            raise WeeklyCollectionError(f"checkpoint evidence missing or changed: {path}")


def _report_row(page: dict[str, Any], source_key: str, target: Any) -> dict[str, Any]:
    if source_key == "walmart_us":
        return {"item_id": target.item_id, "page_number": page["page_number"],
                "evidence_path": page["evidence_path"], "evidence_sha256": page["evidence_sha256"],
                "raw_review_count": page["raw_review_count"], "continuation": page.get("continuation")}
    if source_key == "home_depot_us":
        return {"internet_id": target.internet_id, "page_number": page["page_number"],
                "raw_evidence_path": page["raw_evidence_path"],
                "raw_evidence_sha256": page["raw_evidence_sha256"],
                "structured_evidence_path": page["structured_evidence_path"],
                "structured_evidence_sha256": page["structured_evidence_sha256"],
                "review_row_count": page["raw_review_count"], "continuation": page.get("continuation")}
    return {"lowes_product_id": target.lowes_product_id, "lowes_item_id": target.lowes_item_id,
            "offset": page["offset"], "page_number": page["page_number"],
            "raw_path": page["raw_path"], "raw_sha256": page["raw_sha256"],
            "structured_path": page["structured_path"], "structured_sha256": page["structured_sha256"],
            "review_count": page["review_count"], "continuation": page.get("continuation")}


def playwright_fetcher(timeout_seconds: int = 45) -> PageFetcher:
    """Return a bounded fresh-browser fetcher. Structured extraction fails closed on drift."""
    def fetch(source_key: str, target: dict[str, Any], page_number: int) -> tuple[bytes, dict[str, Any] | None]:
        import re
        from playwright.sync_api import sync_playwright
        url = _source_url(source_key, type("Target", (), target)(), page_number)
        with sync_playwright() as runtime:
            browser = runtime.chromium.launch(headless=True)
            page = browser.new_page(locale="en-US")
            response = page.goto(url, wait_until="domcontentloaded", timeout=timeout_seconds * 1000)
            if response is None or response.status in {401, 403, 429}:
                raise WeeklyCollectionError(f"access blocked with HTTP {response.status if response else 'unknown'}")
            page.wait_for_timeout(2500)
            html = page.content().encode("utf-8")
            visible = " ".join(page.locator("body").inner_text()[:5000].casefold().split())
            title = page.title().casefold()
            if (page.locator("#px-captcha, iframe[src*='captcha']").count() or
                    any(marker in title for marker in ("robot or human", "access denied", "captcha")) or
                    any(marker in visible for marker in ("verify you are human", "access denied"))):
                raise WeeklyCollectionError("access challenge detected")
            first_row = 0
            if source_key == "home_depot_us" and page_number > 1:
                for number in range(2, page_number + 1):
                    control = page.get_by_role("button", name=re.compile(rf"^({number}|next)$", re.I)).first
                    if control.count() == 0:
                        control = page.get_by_role("link", name=re.compile(rf"^({number}|next)$", re.I)).first
                    if control.count() == 0:
                        raise WeeklyCollectionError("Home Depot numbered continuation control missing")
                    control.click(timeout=10000)
                    page.wait_for_timeout(2500)
                html = page.content().encode("utf-8")
            if source_key == "lowes_us" and page_number > 1:
                for _ in range(2, page_number + 1):
                    first_row = page.locator('[data-testid*="review"], [class*="review-card"], [class*="ReviewCard"]').count()
                    control = page.get_by_role("button", name=re.compile(r"show\s+10\s+more", re.I)).first
                    if control.count() == 0:
                        raise WeeklyCollectionError("Lowe's continuation control missing")
                    control.click(timeout=10000)
                    page.wait_for_timeout(2500)
                html = page.content().encode("utf-8")
            if page_number > 1:
                visible = " ".join(page.locator("body").inner_text()[:5000].casefold().split())
                if (page.locator("#px-captcha, iframe[src*='captcha']").count() or
                        any(marker in page.title().casefold() for marker in ("robot or human", "access denied", "captcha")) or
                        any(marker in visible for marker in ("verify you are human", "access denied"))):
                    raise WeeklyCollectionError("access challenge detected after continuation")
            structured = None if source_key == "walmart_us" else _extract_review_cards(
                page, source_key, target, page.url, page_number=page_number, first_row=first_row)
            browser.close()
            return html, structured
    return fetch


def _extract_review_cards(page: Any, source_key: str, target: dict[str, Any], url: str,
                          *, page_number: int = 1, first_row: int = 0) -> dict[str, Any]:
    import re
    rows = page.locator('[data-testid*="review"], [class*="review-card"], [class*="ReviewCard"]').all()
    reviews = []
    for index, row in enumerate(rows[first_row:first_row + 100], start=first_row):
        text = " ".join(row.inner_text().split())
        if len(text) < 20:
            continue
        reviews.append({"native_review_id": row.get_attribute("data-review-id"), "body": text,
                        "raw_metadata": {"row_index": index, "deterministic_dom_extraction": True}})
    if not reviews:
        raise WeeklyCollectionError("review layout not recognized; deterministic extraction stopped")
    title = page.title()
    visible = page.locator("body").inner_text()
    expected_brand = str(target["brand_name"])
    expected_model = str(target.get("manufacturer_model") or "")
    model_observed = bool(expected_model and expected_model.casefold() in page.content().casefold())
    brand_observed = expected_brand.casefold() in visible.casefold()
    target_id = str(target["internet_id"] if source_key == "home_depot_us" else target["lowes_product_id"])
    url_observed = url.rstrip("/").split("/")[-1] == target_id
    if not brand_observed or not url_observed:
        raise WeeklyCollectionError("rendered listing identity could not be verified")
    listing = {"canonical_url": url, "title": title, "brand_name": expected_brand,
               "model_number": expected_model if model_observed else None,
               "manufacturer_part_number": None,
               "pack_quantity": None, "availability": "unknown"}
    identity_evidence = {"url_target_observed": url_observed, "brand_observed": brand_observed,
                         "model_observed": model_observed}
    if source_key == "home_depot_us":
        next_control = page.get_by_role("button", name=re.compile(rf"^({page_number + 1}|next)$", re.I))
        next_link = page.get_by_role("link", name=re.compile(rf"^({page_number + 1}|next)$", re.I))
        next_page = page_number + 1 if next_control.count() or next_link.count() else None
        return {"schema_version": "1.0.0", "source": "Home Depot US",
                "internet_id": target["internet_id"], "source_url": url,
                "page_number": page_number, "next_page": next_page, "total_pages": None,
                "listing": listing, "identity_evidence": identity_evidence, "reviews": reviews}
    more = page.get_by_role("button", name=re.compile(r"show\s+10\s+more", re.I))
    return {"schema_version": "1.0.0", "source": "Lowe's",
            "lowes_product_id": target["lowes_product_id"], "lowes_item_id": target["lowes_item_id"],
            "source_url": url, "offset": first_row, "page_size": len(reviews),
            "next_offset": first_row + len(reviews) if more.count() else None,
            "total_results": None, "listing": listing,
            "identity_evidence": identity_evidence, "reviews": reviews}
