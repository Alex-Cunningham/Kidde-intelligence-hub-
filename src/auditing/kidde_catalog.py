from __future__ import annotations

import json
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable
from copy import deepcopy
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from src.collectors.kidde import parse_kidde_product_page
from src.collectors.kidde_discovery import (
    DEFAULT_KIDDE_CATEGORY_URLS,
    KiddeUnifiedDiscoveryResult,
)
from src.models.products import CollectedProduct
from src.processing.normalization import normalize_identifier, normalize_product


MANIFEST_SCHEMA_VERSION = 1
_CHANGE_FIELDS = (
    "model_number",
    "manufacturer_sku",
    "product_title",
    "category",
    "family",
    "lifecycle",
)


def utc_timestamp(clock: Callable[[], datetime] | None = None) -> str:
    value = (clock or (lambda: datetime.now(timezone.utc)))()
    return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def load_manifest(path: Path) -> dict[str, Any] | None:
    if not path.exists():
        return None
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict) or not isinstance(payload.get("products"), list):
        raise ValueError(f"{path} is not a valid Kidde catalog manifest")
    return payload


def write_json_atomic(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=False) + "\n",
        encoding="utf-8",
    )
    temporary.replace(path)


def build_manifest(
    discovery: KiddeUnifiedDiscoveryResult,
    fetch_product: Callable[[str], str],
    previous_manifest: dict[str, Any] | None = None,
    parser: Callable[[str, str], CollectedProduct] = parse_kidde_product_page,
    observed_at: str | None = None,
    max_parse_products: int | None = None,
) -> dict[str, Any]:
    """Parse currently discovered URLs and preserve absent prior URLs as not observed."""
    observed_at = observed_at or utc_timestamp()
    previous_by_url = {
        item["url"]: item
        for item in (previous_manifest or {}).get("products", [])
        if isinstance(item, dict) and isinstance(item.get("url"), str)
    }
    products: list[dict[str, Any]] = []
    stop_reason: str | None = None

    for position, (url, discovered) in enumerate(sorted(discovery.urls.items())):
        prior = previous_by_url.get(url)
        entry: dict[str, Any] = {
            "url": url,
            "discovery_sources": [asdict(source) for source in discovered.sources],
            "category_hints": sorted(
                {source.category_hint for source in discovered.sources if source.category_hint}
            ),
            "first_seen": prior.get("first_seen", observed_at) if prior else observed_at,
            "last_seen": observed_at,
            "observation_status": "observed",
            "parse_status": "not_attempted",
            "model_number": None,
            "manufacturer_sku": None,
            "product_title": None,
            "category": None,
            "lifecycle": None,
            "family": None,
            "manual_review": False,
            "manual_review_reason": None,
            "parse_error": None,
        }
        if stop_reason:
            entry["parse_error"] = f"not attempted: {stop_reason}"
        elif max_parse_products is not None and position >= max_parse_products:
            entry["parse_error"] = "not attempted: parse limit reached"
        else:
            try:
                html = fetch_product(url)
                product = parser(html, url)
                normalized = normalize_product(product)
            except Exception as exc:
                entry["parse_status"] = "failed"
                entry["parse_error"] = str(exc)
                if _is_access_restriction(exc):
                    stop_reason = f"access restriction after {url}: {exc}"
            else:
                entry.update(
                    parse_status="success",
                    model_number=normalized.normalized_model_number,
                    manufacturer_sku=normalized.normalized_manufacturer_sku,
                    product_title=normalized.title,
                    category=normalized.category_name,
                    lifecycle=normalized.lifecycle_status.value,
                    family=normalized.product_family_name,
                    manual_review=normalized.requires_manual_review,
                    manual_review_reason=normalized.review_reason,
                )
        products.append(entry)

    observed_urls = set(discovery.urls)
    for url, prior in sorted(previous_by_url.items()):
        if url in observed_urls:
            continue
        entry = deepcopy(prior)
        entry["observation_status"] = "not_observed"
        # Absence is not lifecycle evidence. Preserve the last successful facts and last_seen.
        products.append(entry)

    products.sort(key=lambda item: item["url"])
    return {
        "schema_version": MANIFEST_SCHEMA_VERSION,
        "generated_at": observed_at,
        "source": "Kidde.com public catalog audit",
        "products": products,
    }


def diff_manifests(
    previous_manifest: dict[str, Any] | None,
    current_manifest: dict[str, Any],
) -> dict[str, Any]:
    previous = {
        item["url"]: item
        for item in (previous_manifest or {}).get("products", [])
        if isinstance(item, dict) and isinstance(item.get("url"), str)
    }
    current_observed = {
        item["url"]: item
        for item in current_manifest["products"]
        if item.get("observation_status") == "observed"
    }
    changes: list[dict[str, Any]] = []
    recovered: list[str] = []
    regressed: list[str] = []
    for url in sorted(previous.keys() & current_observed.keys()):
        before = previous[url]
        after = current_observed[url]
        field_changes = {
            field: {"previous": before.get(field), "current": after.get(field)}
            for field in _CHANGE_FIELDS
            if before.get(field) != after.get(field)
        }
        if field_changes:
            changes.append({"url": url, "fields": field_changes})
        if before.get("parse_status") == "failed" and after.get("parse_status") == "success":
            recovered.append(url)
        if before.get("parse_status") == "success" and after.get("parse_status") == "failed":
            regressed.append(url)
    return {
        "newly_discovered_urls": sorted(current_observed.keys() - previous.keys()),
        "not_observed_urls": sorted(previous.keys() - current_observed.keys()),
        "changed_product_fields": changes,
        "previous_parse_failures_now_successful": recovered,
        "previous_parse_successes_now_failed": regressed,
    }


def build_audit_report(
    discovery: KiddeUnifiedDiscoveryResult,
    manifest: dict[str, Any],
    previous_manifest: dict[str, Any] | None = None,
    category_urls: Iterable[str] = DEFAULT_KIDDE_CATEGORY_URLS,
    low_category_threshold: int = 2,
) -> dict[str, Any]:
    observed = [
        item for item in manifest["products"] if item.get("observation_status") == "observed"
    ]
    strategies_by_url = {
        url: {source.strategy for source in item.sources}
        for url, item in discovery.urls.items()
    }
    by_strategy: Counter[str] = Counter()
    for strategies in strategies_by_url.values():
        by_strategy.update(strategies)
    overlaps: dict[str, int] = {}
    strategy_names = sorted(by_strategy)
    for index, left in enumerate(strategy_names):
        for right in strategy_names[index + 1 :]:
            count = sum(
                left in strategies and right in strategies
                for strategies in strategies_by_url.values()
            )
            if count:
                overlaps[f"{left} + {right}"] = count

    category_counts: Counter[str] = Counter()
    for item in observed:
        if item.get("category"):
            category_counts[item["category"]] += 1
        elif item.get("category_hints"):
            category_counts[item["category_hints"][0]] += 1
        else:
            category_counts["Unknown"] += 1
    family_counts = Counter(item.get("family") or "Unmapped" for item in observed)
    lifecycle_counts = Counter(item.get("lifecycle") or "unknown" for item in observed)

    category_discovery_counts: Counter[str] = Counter()
    for item in discovery.urls.values():
        for hint in {
            source.category_hint
            for source in item.sources
            if source.strategy == "kidde_category_pages" and source.category_hint
        }:
            category_discovery_counts[hint] += 1
    category_warnings = []
    audited_category_urls = dict.fromkeys((*category_urls, *discovery.category_pages_attempted))
    for url in audited_category_urls:
        hint = _category_hint(url)
        count = category_discovery_counts[hint]
        if count == 0:
            category_warnings.append(
                {"category": hint, "count": 0, "severity": "zero_products"}
            )
        elif count < low_category_threshold:
            category_warnings.append(
                {"category": hint, "count": count, "severity": "unexpectedly_low"}
            )

    model_duplicates = _identifier_duplicates(observed, "model_number")
    sku_duplicates = _identifier_duplicates(observed, "manufacturer_sku")
    category_strategy = "kidde_category_pages"
    sitemap_strategy = "kidde_sitemap"
    reviewed_strategy = "reviewed_url_file"
    category_urls_found = {
        url for url, strategies in strategies_by_url.items() if category_strategy in strategies
    }
    sitemap_urls_found = {
        url for url, strategies in strategies_by_url.items() if sitemap_strategy in strategies
    }
    reviewed_urls_found = {
        url for url, strategies in strategies_by_url.items() if reviewed_strategy in strategies
    }

    return {
        "generated_at": manifest["generated_at"],
        "dry_run": True,
        "azure_sql_contacted": False,
        "discovery": {
            "total_unique_urls": len(discovery.urls),
            "urls_by_strategy": dict(sorted(by_strategy.items())),
            "urls_by_category_hint": dict(sorted(category_discovery_counts.items())),
            "strategy_overlap": overlaps,
            "urls_found_by_multiple_strategies": sum(
                len(strategies) > 1 for strategies in strategies_by_url.values()
            ),
            "urls_unique_to_category_discovery": sorted(
                url for url in category_urls_found if strategies_by_url[url] == {category_strategy}
            ),
            "urls_unique_to_sitemap_discovery": sorted(
                url for url in sitemap_urls_found if strategies_by_url[url] == {sitemap_strategy}
            ),
            "reviewed_urls_not_found_elsewhere": sorted(
                url for url in reviewed_urls_found if strategies_by_url[url] == {reviewed_strategy}
            ),
            "duplicate_normalized_urls_suppressed": (
                discovery.duplicate_normalized_urls_suppressed
            ),
            "pages_visited": discovery.pages_visited,
            "pagination": {
                "detected": bool(discovery.pagination_links_discovered),
                "links_discovered": discovery.pagination_links_discovered,
                "pages_visited": discovery.pagination_pages_visited,
            },
            "failed_pages_or_categories": [asdict(issue) for issue in discovery.issues],
            "stopped_for_access_restriction": discovery.stopped_for_access_restriction,
            "category_warnings": category_warnings,
        },
        "parsing": {
            "successful_parses": sum(item.get("parse_status") == "success" for item in observed),
            "failed_parses": sum(item.get("parse_status") == "failed" for item in observed),
            "not_attempted_parses": sum(
                item.get("parse_status") == "not_attempted" for item in observed
            ),
            "manual_review_parses": sum(
                item.get("parse_status") == "success" and item.get("manual_review")
                for item in observed
            ),
            "model_duplicates": model_duplicates,
            "manufacturer_sku_duplicates": sku_duplicates,
        },
        "distributions": {
            "category": dict(sorted(category_counts.items())),
            "product_family": dict(sorted(family_counts.items())),
            "lifecycle": dict(sorted(lifecycle_counts.items())),
        },
        "manifest_diff": diff_manifests(previous_manifest, manifest),
    }


def _identifier_duplicates(products: list[dict[str, Any]], field: str) -> list[dict[str, Any]]:
    urls_by_identifier: defaultdict[str, list[str]] = defaultdict(list)
    for item in products:
        identifier = normalize_identifier(item.get(field))
        if identifier:
            urls_by_identifier[identifier].append(item["url"])
    return [
        {"identifier": identifier, "urls": sorted(urls)}
        for identifier, urls in sorted(urls_by_identifier.items())
        if len(urls) > 1
    ]


def _category_hint(value: str) -> str:
    slug = value.rstrip("/").rsplit("/", 1)[-1]
    return slug.replace("-", " ").title()


def _is_access_restriction(exc: Exception) -> bool:
    message = str(exc).casefold()
    return any(
        marker in message
        for marker in ("http 401", "http 403", "http 429", "captcha", "access challenge")
    )
