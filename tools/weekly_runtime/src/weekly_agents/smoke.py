from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urlsplit

from bs4 import BeautifulSoup, Comment

from src.collectors.walmart_reviews import WalmartReviewAdapterError
from src.collectors.lowes_reviews import LowesReviewObservation, lowes_synthetic_identity_hash
from src.collectors.walmart_reviews import WalmartReviewSourceAdapter, WalmartReviewTarget
from src.orchestration.weekly import canonical_sha256, sha256_file


CHALLENGE_MARKERS = (
    "captcha", "verify you are human", "robot or human", "access denied",
    "unusual traffic", "temporarily blocked",
)
SOURCE_HOSTS = {
    "walmart_us": {"www.walmart.com"},
    "home_depot_us": {"www.homedepot.com", "homedepot.com"},
    "lowes_us": {"www.lowes.com", "lowes.com"},
}


class SmokeContractError(RuntimeError):
    pass


class AccessRestricted(SmokeContractError):
    pass


class SmokeDiagnosticError(SmokeContractError):
    def __init__(self, message: str, *, failure_class: str, diagnostics: dict[str, Any],
                 sanitized_dom: bytes, screenshot: bytes | None, retryable: bool) -> None:
        super().__init__(message)
        self.failure_class = failure_class
        self.diagnostics = diagnostics
        self.sanitized_dom = sanitized_dom
        self.screenshot = screenshot
        self.retryable = retryable


@dataclass(frozen=True)
class SmokeCapture:
    identity: dict[str, Any]
    before_rows: list[dict[str, Any]]
    after_rows: list[dict[str, Any]]
    before_raw: bytes
    after_raw: bytes
    continuation: str
    limitations: list[str]
    browser_retries: int = 0


def load_smoke_manifest(path: Path, root: Path) -> tuple[dict[str, Any], dict[str, Any]]:
    manifest = json.loads(path.read_text(encoding="utf-8"))
    if manifest.get("schema_version") != "weekly-source-smoke-v1":
        raise SmokeContractError("unsupported smoke manifest")
    source = str(manifest.get("source_key"))
    if source not in SOURCE_HOSTS:
        raise SmokeContractError("unsupported smoke source")
    url = str(manifest.get("product_url", ""))
    if urlsplit(url).scheme != "https" or urlsplit(url).hostname not in SOURCE_HOSTS[source]:
        raise SmokeContractError("smoke URL is outside the authorized retailer host")
    parent_value = Path(str(manifest["parent_manifest"]))
    if parent_value.is_absolute():
        raise SmokeContractError("parent manifest must be repository-relative")
    parent = (root / parent_value).resolve()
    try:
        parent.relative_to(root.resolve())
    except ValueError as exc:
        raise SmokeContractError("parent manifest leaves repository") from exc
    if not parent.is_file() or sha256_file(parent) != manifest["parent_manifest_sha256"]:
        raise SmokeContractError("parent manifest missing or hash changed")
    payload = json.loads(parent.read_text(encoding="utf-8"))
    field, target_id = manifest["target_id_field"], str(manifest["target_id"])
    matches = [row for row in payload.get("targets", []) if str(row.get(field)) == target_id]
    if len(matches) != 1:
        raise SmokeContractError("smoke target is not unique in governed parent manifest")
    target = matches[0]
    if canonical_sha256(target) != manifest["governed_target_sha256"]:
        raise SmokeContractError("governed target hash changed")
    if str(target.get("product_url")) != url:
        raise SmokeContractError("smoke URL differs from governed target")
    if int(manifest.get("maximum_transient_retries", -1)) != 1:
        raise SmokeContractError("smoke retry limit must be exactly one")
    return manifest, target


def detect_access_restriction(*, status: int | None, text: str) -> None:
    if status in {401, 403, 429}:
        raise AccessRestricted(f"retailer returned HTTP {status}")
    lowered = text.casefold()
    marker = next((value for value in CHALLENGE_MARKERS if value in lowered), None)
    if marker:
        raise AccessRestricted(f"access challenge detected: {marker}")


def walmart_challenge_evidence(*, status: int | None, final_url: str, title: str,
                               visible_text: str, visible_selectors: dict[str, bool],
                               has_next_data: bool) -> dict[str, Any]:
    """Detect rendered Walmart access control without scanning scripts/configuration."""
    reasons: list[str] = []
    if status in {401, 403, 429}:
        reasons.append(f"http_status:{status}")
    path = urlsplit(final_url).path.casefold()
    if any(part in path for part in ("/blocked", "/captcha", "/challenge", "/verify-human")):
        reasons.append("challenge_endpoint")
    normalized_title = " ".join(title.casefold().split())
    if any(marker in normalized_title for marker in (
        "robot or human", "verify you are human", "access denied", "are you a human",
    )):
        reasons.append("challenge_title")
    visible = " ".join(visible_text.casefold().split())
    rendered_marker = any(marker in visible for marker in (
        "verify you are human", "robot or human", "press and hold", "complete the captcha",
    ))
    visible_container = any(bool(value) for value in visible_selectors.values())
    if visible_container:
        reasons.append("visible_challenge_container")
    if not has_next_data and rendered_marker:
        reasons.append("missing_payload_with_visible_challenge")
    return {
        "is_challenge": bool(reasons), "reasons": reasons,
        "http_status": status, "final_url": _sanitize_url(final_url), "page_title": title,
        "has_next_data": has_next_data, "visible_selectors": visible_selectors,
        "rendered_challenge_text": rendered_marker,
    }


def review_fingerprint(row: dict[str, Any]) -> str:
    material = {key: _stable(row.get(key)) for key in (
        "native_review_id", "review_date", "rating", "title", "body",
        "reviewer_display_name", "reviewed_product_name", "reviewed_model",
    )}
    return canonical_sha256(material)


def compare_appended_rows(before: list[dict[str, Any]], after: list[dict[str, Any]]) -> list[str]:
    prior = {review_fingerprint(row) for row in before}
    current = {review_fingerprint(row) for row in after}
    return sorted(current - prior)


def validate_rows(source_key: str, rows: list[dict[str, Any]]) -> list[str]:
    issues: list[str] = []
    if not rows:
        return ["no visible review rows"]
    for index, row in enumerate(rows):
        if row.get("rating") in {None, ""}:
            issues.append(f"row {index}: rating missing")
        if row.get("review_date") in {None, ""}:
            issues.append(f"row {index}: date missing")
        if not row.get("body") and not row.get("title"):
            issues.append(f"row {index}: text and title missing")
        if source_key == "walmart_us" and not row.get("native_review_id"):
            issues.append(f"row {index}: Walmart native review ID missing")
        if source_key == "home_depot_us" and not row.get("native_review_id"):
            first = review_fingerprint(row)
            second = review_fingerprint(dict(row))
            if first != second:
                issues.append(f"row {index}: Home Depot synthetic identity is unstable")
        if source_key == "lowes_us" and not row.get("native_review_id"):
            try:
                observation = LowesReviewObservation.model_validate(row)
                first = lowes_synthetic_identity_hash("smoke-destination", observation)
                second = lowes_synthetic_identity_hash("smoke-destination", observation)
                if first != second:
                    issues.append(f"row {index}: Lowe's synthetic identity is unstable")
            except ValueError as exc:
                issues.append(f"row {index}: Lowe's synthetic identity inputs invalid: {exc}")
    return issues


def run_source_smoke(manifest_path: Path, output_root: Path, root: Path,
                     capture: Callable[[dict[str, Any], dict[str, Any]], SmokeCapture]) -> dict[str, Any]:
    manifest, target = load_smoke_manifest(manifest_path, root)
    source = manifest["source_key"]
    output_root.mkdir(parents=True, exist_ok=True)
    raw_root = output_root / "raw_evidence"
    raw_root.mkdir(exist_ok=True)
    started = datetime.now(timezone.utc).isoformat()
    try:
        result = capture(manifest, target)
        before_path = _immutable(raw_root / "before.html", result.before_raw)
        after_path = _immutable(raw_root / "after.html", result.after_raw)
        issues = validate_identity(manifest, result.identity)
        issues.extend(validate_rows(source, result.before_rows))
        issues.extend(validate_rows(source, result.after_rows))
        new_rows = compare_appended_rows(result.before_rows, result.after_rows)
        if not new_rows:
            issues.append("continuation produced no genuinely new review fingerprint")
        if result.continuation != manifest["continuation_contract"]:
            issues.append("continuation behavior differs from smoke contract")
        color = "RED" if issues else ("YELLOW" if result.limitations else "GREEN")
        reason = "; ".join(issues or result.limitations) or "required evidence and continuation validated"
        metrics = {"before_rows": len(result.before_rows), "after_rows": len(result.after_rows),
                   "new_fingerprints": len(new_rows), "ai_calls": 0,
                   "browser_retries": result.browser_retries}
        evidence = [{"path": before_path, "sha256": sha256_file(Path(before_path))},
                    {"path": after_path, "sha256": sha256_file(Path(after_path))}]
    except Exception as exc:
        color, reason = "RED", f"{type(exc).__name__}: {exc}"
        evidence = []
        if isinstance(exc, SmokeDiagnosticError):
            dom_path = _immutable(raw_root / "sanitized-final-dom.html", exc.sanitized_dom)
            evidence.append({"path": dom_path, "sha256": sha256_file(Path(dom_path))})
            if exc.screenshot:
                screenshot_path = _immutable(raw_root / "final-page.png", exc.screenshot)
                evidence.append({"path": screenshot_path, "sha256": sha256_file(Path(screenshot_path))})
            diagnostic_path = output_root / "failure_diagnostics.json"
            _json(diagnostic_path, exc.diagnostics)
            evidence.append({"path": str(diagnostic_path.resolve()), "sha256": sha256_file(diagnostic_path)})
            failure_class = exc.failure_class
        else:
            failure_path = _immutable(raw_root / "capture-failure.txt", (reason + "\n").encode())
            evidence.append({"path": failure_path, "sha256": sha256_file(Path(failure_path))})
            failure_class = "collector_failure"
        metrics, evidence = {
            "before_rows": 0, "after_rows": 0, "new_fingerprints": 0,
            "ai_calls": 0, "browser_retries": 0,
            "failure_class": failure_class,
        }, evidence
    result_payload = {"schema_version": "weekly-source-smoke-result-v1", "source_key": source,
                      "target_id": manifest["target_id"], "color": color, "reason": reason,
                      "started_at": started, "ended_at": datetime.now(timezone.utc).isoformat(),
                      "metrics": metrics, "evidence": evidence,
                      "production_write_executed": False, "power_bi_modified": False,
                      "agent_reach_enabled": False}
    report = {"run_id": manifest["run_label"], "source_key": source,
              "targets_attempted": 1, "targets_completed": int(color != "RED"),
              "targets_blocked": int(color == "RED"), "evidence_files": evidence,
              "status": color, "reason": reason}
    checkpoint = {"run_id": manifest["run_label"], "source_key": source,
                  "target_id": manifest["target_id"], "status": color,
                  "evidence": evidence, "retry_count": metrics.get("browser_retries", 0)}
    qa = {"source_key": source, "disposition": "GO" if color == "GREEN" else (
        "NEEDS HUMAN REVIEW" if color == "YELLOW" else "NO-GO"),
        "findings": [] if color == "GREEN" else [{"artifact": str((output_root / "smoke_result.json").resolve()),
                                                     "detail": reason}]}
    _json(output_root / "collection_report.json", report)
    _json(output_root / "checkpoint.json", checkpoint)
    _json(output_root / "qa_report.json", qa)
    _json(output_root / "smoke_result.json", result_payload)
    return result_payload


def validate_identity(manifest: dict[str, Any], observed: dict[str, Any]) -> list[str]:
    issues = []
    if str(observed.get("target_id")) != str(manifest["target_id"]):
        issues.append("listing identity mismatch")
    if _stable(observed.get("brand")) != _stable(manifest["expected_brand"]):
        issues.append("brand identity mismatch")
    if _stable(observed.get("model")) != _stable(manifest["expected_model"]):
        issues.append("model identity mismatch")
    if int(observed.get("pack_quantity") or 0) != int(manifest["expected_pack_quantity"]):
        issues.append("pack identity mismatch")
    return issues


def playwright_capture(manifest: dict[str, Any], target: dict[str, Any]) -> SmokeCapture:
    from playwright.sync_api import sync_playwright

    with sync_playwright() as runtime:
        browser = runtime.chromium.launch(headless=True)
        context = browser.new_context(locale="en-US")
        if context.cookies():
            raise SmokeContractError("fresh browser context unexpectedly contains cookies")
        page = context.new_page()
        source = manifest["source_key"]
        try:
            if source == "walmart_us":
                captured = _capture_walmart(page, manifest, target)
            elif source == "home_depot_us":
                captured = _capture_home_depot(page, manifest, target)
            else:
                captured = _capture_lowes(page, manifest, target)
            return captured
        except Exception as exc:
            diagnostics, dom, screenshot = _failure_snapshot(page, source, exc)
            failure_class = _failure_class(exc)
            raise SmokeDiagnosticError(
                f"{type(exc).__name__}: {exc}", failure_class=failure_class,
                diagnostics=diagnostics, sanitized_dom=dom, screenshot=screenshot,
                retryable=failure_class == "transient_transport",
            ) from exc
        finally:
            context.close()
            browser.close()


def _capture_walmart(page: Any, manifest: dict[str, Any], target: dict[str, Any]) -> SmokeCapture:
    target_model = _walmart_target(target)
    adapter = WalmartReviewSourceAdapter()
    base = f"https://www.walmart.com/reviews/product/{target_model.item_id}?sort=relevancy&page=1"
    response = page.goto(base, wait_until="domcontentloaded", timeout=45000)
    _remember_response(page, response)
    page.wait_for_timeout(2000)
    before = page.content().encode()
    evidence = _walmart_page_challenge_evidence(page, response)
    setattr(page, "_kidde_challenge_evidence", evidence)
    if evidence["is_challenge"]:
        raise AccessRestricted("Walmart rendered an access challenge: " + ", ".join(evidence["reasons"]))
    first = adapter.parse_review_page(before, target=target_model, source_url=base, requested_page=1,
                                      captured_at=datetime.now(timezone.utc))
    if first.next_page != 2:
        raise SmokeContractError("Walmart did not expose an explicit sequential page 2")
    next_url = f"https://www.walmart.com/reviews/product/{target_model.item_id}?sort=relevancy&page=2"
    response = page.goto(next_url, wait_until="domcontentloaded", timeout=45000)
    _remember_response(page, response)
    page.wait_for_timeout(2000)
    after = page.content().encode()
    evidence = _walmart_page_challenge_evidence(page, response)
    setattr(page, "_kidde_challenge_evidence", evidence)
    if evidence["is_challenge"]:
        raise AccessRestricted("Walmart rendered an access challenge: " + ", ".join(evidence["reasons"]))
    second = adapter.parse_review_page(after, target=target_model, source_url=next_url, requested_page=2,
                                       captured_at=datetime.now(timezone.utc))
    rows1 = [_walmart_row(row) for row in first.reviews]
    rows2 = [_walmart_row(row) for row in second.reviews]
    return SmokeCapture({"target_id": first.listing.item_id, "brand": target_model.brand_name,
                         "model": manifest["expected_model"], "pack_quantity": target_model.pack_quantity},
                        rows1, rows2, before, after, "explicit_next_page", [])


def _capture_home_depot(page: Any, manifest: dict[str, Any], target: dict[str, Any]) -> SmokeCapture:
    response = page.goto(manifest["product_url"], wait_until="domcontentloaded", timeout=45000)
    _remember_response(page, response)
    page.wait_for_timeout(3000)
    before = page.content().encode()
    detect_access_restriction(status=response.status if response else None,
                              text=page.locator("body").inner_text())
    rows1 = _ensure_review_rows(page)
    control = page.get_by_role("button", name=re.compile(r"^(2|next)$", re.I)).first
    if control.count() == 0:
        control = page.get_by_role("link", name=re.compile(r"^(2|next)$", re.I)).first
    if control.count() == 0:
        raise SmokeContractError("Home Depot numbered next-page control not found")
    control.click(timeout=10000)
    page.wait_for_timeout(2500)
    after = page.content().encode()
    rows2 = _ensure_review_rows(page)
    return SmokeCapture(_rendered_identity(page, manifest, before),
                        rows1, rows2, before, after, "numbered_next_page", [])


def _capture_lowes(page: Any, manifest: dict[str, Any], target: dict[str, Any]) -> SmokeCapture:
    response = page.goto(manifest["product_url"], wait_until="domcontentloaded", timeout=45000)
    _remember_response(page, response)
    page.wait_for_timeout(3000)
    before = page.content().encode()
    detect_access_restriction(status=response.status if response else None,
                              text=page.locator("body").inner_text())
    rows1 = _ensure_review_rows(page)
    control = page.get_by_role("button", name=re.compile(r"show\s+10\s+more", re.I)).first
    if control.count() == 0:
        raise SmokeContractError("Lowe's Show 10 More control not found")
    control.click(timeout=10000)
    page.wait_for_timeout(2500)
    after = page.content().encode()
    rows2 = _ensure_review_rows(page)
    if not compare_appended_rows(rows1, rows2):
        raise SmokeContractError("Lowe's Show 10 More appended no new evidence")
    return SmokeCapture(_rendered_identity(page, manifest, before),
                        rows1, rows2, before, after, "show_10_more_click_compare", [])


def _rendered_identity(page: Any, manifest: dict[str, Any], raw: bytes) -> dict[str, Any]:
    text = raw.decode(errors="ignore")
    visible = " ".join(page.locator("body").inner_text().split())
    target_id = manifest["target_id"] if str(manifest["target_id"]) in page.url else None
    brand = manifest["expected_brand"] if manifest["expected_brand"].casefold() in visible.casefold() else None
    model = manifest["expected_model"] if manifest["expected_model"].casefold() in text.casefold() else None
    packs = {int(value) for value in re.findall(r"\b(\d{1,2})\s*[- ]?pack\b", visible, flags=re.I)}
    expected = int(manifest["expected_pack_quantity"])
    pack = expected if not packs else (expected if packs == {expected} else -1)
    return {"target_id": target_id, "brand": brand, "model": model, "pack_quantity": pack}


def _visible_review_rows(page: Any) -> list[dict[str, Any]]:
    return page.evaluate("""() => {
      const candidates = [...document.querySelectorAll('[data-testid*="review" i], [data-review-id], article[class*="review" i], div[class*="review-card" i]')];
      const unique = []; const seen = new Set();
      for (const node of candidates) {
        const body = (node.innerText || '').replace(/\\s+/g, ' ').trim();
        if (body.length < 30 || seen.has(body)) continue;
        const ratingNode = node.querySelector('[aria-label*="star" i], [data-rating], [class*="rating" i]');
        const dateNode = node.querySelector('time, [class*="date" i], [data-testid*="date" i]');
        const titleNode = node.querySelector('h2,h3,h4,[class*="title" i]');
        const ratingText = ratingNode ? (ratingNode.getAttribute('aria-label') || ratingNode.getAttribute('data-rating') || ratingNode.textContent || '') : '';
        const match = ratingText.match(/[0-5](?:\\.\\d+)?/);
        unique.push({native_review_id: node.getAttribute('data-review-id') || node.id || null,
          rating: match ? match[0] : null, review_date: dateNode ? dateNode.textContent.trim() : null,
          title: titleNode ? titleNode.textContent.trim() : null, body, reviewer_display_name: null});
        seen.add(body);
      }
      return unique;
    }""")


def _ensure_review_rows(page: Any) -> list[dict[str, Any]]:
    region = page.locator('[id*="review" i], [data-testid*="review" i]').first
    if region.count():
        region.scroll_into_view_if_needed(timeout=5000)
        page.wait_for_timeout(1000)
    rows = _visible_review_rows(page)
    if rows:
        return rows
    control = page.get_by_role("button", name=re.compile(r"reviews?", re.I)).first
    if control.count():
        control.click(timeout=5000)
        page.wait_for_timeout(1500)
    return _visible_review_rows(page)


def _walmart_page_challenge_evidence(page: Any, response: Any) -> dict[str, Any]:
    selectors = {
        "px_captcha": _visible(page, "#px-captcha"),
        "captcha_iframe": _visible(page, 'iframe[src*="captcha" i]'),
        "challenge_form": _visible(page, 'form[action*="challenge" i]'),
        "challenge_testid": _visible(page, '[data-testid*="captcha" i], [data-testid*="challenge" i]'),
        "challenge_container": _visible(page, '[class*="captcha-container" i], [class*="challenge-container" i]'),
    }
    return walmart_challenge_evidence(
        status=response.status if response else None,
        final_url=page.url,
        title=page.title(),
        visible_text=page.locator("body").inner_text(),
        visible_selectors=selectors,
        has_next_data=page.locator("script#__NEXT_DATA__").count() > 0,
    )


def _visible(page: Any, selector: str) -> bool:
    locator = page.locator(selector).first
    try:
        return locator.count() > 0 and locator.is_visible()
    except Exception:
        return False


def _remember_response(page: Any, response: Any) -> None:
    setattr(page, "_kidde_http_status", response.status if response else None)


def _failure_snapshot(page: Any, source_key: str, error: Exception) -> tuple[dict[str, Any], bytes, bytes | None]:
    try:
        raw = page.content()
    except Exception:
        raw = "<html><body>DOM unavailable after failure.</body></html>"
    sanitized = sanitize_dom(raw).encode("utf-8")
    try:
        screenshot = page.screenshot(full_page=True)
    except Exception:
        screenshot = None
    try:
        title = page.title()
    except Exception:
        title = ""
    try:
        review_candidates = page.locator(
            '[data-testid*="review" i], [data-review-id], article[class*="review" i], div[class*="review-card" i]'
        ).count()
    except Exception:
        review_candidates = 0
    if source_key == "walmart_us":
        challenge = getattr(page, "_kidde_challenge_evidence", None)
        if challenge is None:
            try:
                challenge = _walmart_page_challenge_evidence(page, None)
            except Exception:
                challenge = {"is_challenge": False, "reasons": ["detector_unavailable"]}
        try:
            has_payload = page.locator("script#__NEXT_DATA__").count() > 0
        except Exception:
            has_payload = False
    else:
        challenge = {"is_challenge": isinstance(error, AccessRestricted),
                     "reasons": [str(error)] if isinstance(error, AccessRestricted) else []}
        has_payload = None
    diagnostics = {
        "schema_version": "weekly-smoke-failure-diagnostics-v1",
        "source_key": source_key,
        "captured_at": datetime.now(timezone.utc).isoformat(),
        "failure_class": _failure_class(error),
        "error_type": type(error).__name__,
        "error": _sanitize_diagnostic_text(str(error))[:1000],
        "final_url": _sanitize_url(getattr(page, "url", "")),
        "http_status": getattr(page, "_kidde_http_status", None),
        "page_title": title[:500],
        "expected_presence": {
            "walmart_next_data": has_payload,
            "visible_review_candidate_count": review_candidates,
        },
        "challenge_detector": challenge,
        "screenshot_captured": screenshot is not None,
        "sanitization": {
            "scripts_removed": True, "form_values_removed": True,
            "cookies_captured": False, "storage_captured": False,
        },
    }
    return diagnostics, sanitized, screenshot


def _failure_class(error: Exception) -> str:
    if isinstance(error, AccessRestricted):
        return "access_control"
    if isinstance(error, WalmartReviewAdapterError) or "__NEXT_DATA__" in str(error):
        return "parser_drift"
    text = str(error).casefold()
    if any(marker in text for marker in ("timeout", "temporarily unavailable", "connection reset")):
        return "transient_transport"
    if isinstance(error, SmokeContractError):
        return "contract_validation"
    return "collector_failure"


def sanitize_dom(raw: str) -> str:
    """Keep rendered structure/text while removing executable and secret-bearing state."""
    soup = BeautifulSoup(raw, "html.parser")
    for node in soup(["script", "style", "noscript"]):
        node.decompose()
    for comment in soup.find_all(string=lambda value: isinstance(value, Comment)):
        comment.extract()
    sensitive_fragments = ("token", "secret", "password", "authorization", "cookie", "session", "nonce")
    for tag in soup.find_all(True):
        for attribute in list(tag.attrs):
            lowered = attribute.casefold()
            if lowered == "value" or any(fragment in lowered for fragment in sensitive_fragments):
                del tag.attrs[attribute]
            elif lowered in {"href", "src", "action"}:
                value = tag.attrs.get(attribute)
                if isinstance(value, str) and value.startswith(("http://", "https://")):
                    tag.attrs[attribute] = _sanitize_url(value)
    text = str(soup)
    text = re.sub(r"(?i)(bearer\s+)[a-z0-9._~+\-/=]+", r"\1[REDACTED]", text)
    text = re.sub(r"(?i)(api[_-]?key|access[_-]?token|session[_-]?id)(\s*[:=]\s*)[^\s<\"']+",
                  r"\1\2[REDACTED]", text)
    return text


def _sanitize_url(value: str) -> str:
    parts = urlsplit(value)
    if not parts.scheme or not parts.netloc:
        return value.split("?", 1)[0].split("#", 1)[0]
    return f"{parts.scheme}://{parts.netloc}{parts.path}"


def _sanitize_diagnostic_text(value: str) -> str:
    value = re.sub(r"https?://[^\s]+", lambda match: _sanitize_url(match.group(0)), value)
    value = re.sub(r"(?i)(bearer\s+)[a-z0-9._~+\-/=]+", r"\1[REDACTED]", value)
    return re.sub(
        r"(?i)(api[_-]?key|access[_-]?token|refresh[_-]?token|password|session[_-]?id)"
        r"(\s*[:=]\s*)[^\s,;]+",
        r"\1\2[REDACTED]",
        value,
    )


def _walmart_target(row: dict[str, Any]) -> WalmartReviewTarget:
    fields = WalmartReviewTarget.model_fields
    value = {key: val for key, val in row.items() if key in fields}
    value.setdefault("canonical_sku_candidate", row.get("manufacturer_sku") or row.get("manufacturer_model"))
    value.setdefault("variant", row.get("variant_name"))
    value.setdefault("mapping_confidence", "1")
    value.setdefault("governance_notes", "Hash-bound supervised smoke target.")
    return WalmartReviewTarget.model_validate(value)


def _walmart_row(row: Any) -> dict[str, Any]:
    return {"native_review_id": row.native_review_id, "review_date": row.review_date.isoformat() if row.review_date else None,
            "rating": str(row.rating) if row.rating is not None else None, "title": row.title,
            "body": row.body, "reviewer_display_name": row.reviewer_display_name,
            "reviewed_product_name": row.reviewed_product_name,
            "reviewed_model": row.reviewed_variant.get("Model")}


def _stable(value: Any) -> str | None:
    if value is None:
        return None
    return " ".join(str(value).split()).casefold() or None


def _immutable(path: Path, payload: bytes) -> str:
    digest = hashlib.sha256(payload).hexdigest()
    final = path.with_name(f"{path.stem}-{digest}{path.suffix}")
    if final.exists() and final.read_bytes() != payload:
        raise SmokeContractError(f"immutable evidence conflict: {final}")
    if not final.exists():
        temporary = final.with_suffix(final.suffix + ".tmp")
        temporary.write_bytes(payload)
        temporary.replace(final)
    return str(final.resolve())


def _json(path: Path, payload: Any) -> None:
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n")
    temporary.replace(path)
