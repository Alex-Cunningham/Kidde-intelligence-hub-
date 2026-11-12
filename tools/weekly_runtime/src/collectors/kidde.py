from __future__ import annotations

import json
import logging
import re
import time
from collections.abc import Iterable, Iterator
from decimal import Decimal
from html import unescape
from typing import Any
from urllib.parse import unquote

import requests
from bs4 import BeautifulSoup

from config.settings import Settings
from src.collectors.base import ProductCollector
from src.collectors.discovery import (
    DiscoveryError,
    FallbackProductUrlDiscovery,
    ProductUrlDiscoveryStrategy,
)
from src.collectors.kidde_discovery import (
    DEFAULT_KIDDE_CATEGORY_URLS,
    KiddeCategoryPageDiscovery,
    KiddeSitemapDiscovery,
    normalize_kidde_product_url,
)
from src.collectors.lowes import CollectionAccessError
from src.models.products import (
    AvailabilityStatus,
    CollectedProduct,
    ProductLifecycleStatus,
    ProductSpecification,
)

LOGGER = logging.getLogger(__name__)


class KiddeProductCollector(ProductCollector):
    source_name = "Kidde.com"
    brand_name = "Kidde"
    collector_name = "kidde_product_catalog"
    collector_version = "0.1.0"

    def __init__(
        self,
        settings: Settings,
        additional_discovery_strategies: Iterable[ProductUrlDiscoveryStrategy] = (),
        discovery: ProductUrlDiscoveryStrategy | None = None,
        category_urls: Iterable[str] = DEFAULT_KIDDE_CATEGORY_URLS,
        session: requests.Session | None = None,
    ) -> None:
        self.settings = settings
        self.session = session or requests.Session()
        self.session.headers.update(
            {
                "User-Agent": settings.kidde_user_agent,
                "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9",
                "Accept-Language": "en-US,en;q=0.8",
            }
        )
        self._last_request_at = 0.0
        self.discovery = discovery or FallbackProductUrlDiscovery(
            (
                KiddeCategoryPageDiscovery(self._fetch, category_urls),
                KiddeSitemapDiscovery(self._fetch),
                *tuple(additional_discovery_strategies),
            )
        )

    def collect(self, max_products: int | None = None) -> Iterator[CollectedProduct]:
        try:
            candidates = self.discovery.discover(max_products=max_products)
        except DiscoveryError as exc:
            raise CollectionAccessError(str(exc)) from exc
        product_urls: dict[str, None] = {}
        for candidate in candidates:
            try:
                product_urls[normalize_kidde_product_url(candidate)] = None
            except (TypeError, ValueError) as exc:
                LOGGER.warning("Rejected unsafe or unrelated Kidde URL %r: %s", candidate, exc)
        if not product_urls:
            raise CollectionAccessError("Discovery returned no valid public Kidde product URLs")

        for url in list(product_urls)[:max_products]:
            try:
                product = self.collect_url(url)
            except ValueError as exc:
                LOGGER.warning("Skipping unparseable Kidde page %s: %s", url, exc)
                continue
            yield product

    def collect_url(self, url: str) -> CollectedProduct:
        """Collect one reviewed manifest URL through the normal Kidde parser path."""
        canonical_url = normalize_kidde_product_url(url)
        html = self._fetch(canonical_url)
        try:
            product = parse_kidde_product_page(html, canonical_url)
        except ValueError:
            if not self.settings.kidde_use_playwright:
                raise
            LOGGER.info("Trying opted-in direct Playwright rendering for %s", canonical_url)
            product = parse_kidde_product_page(
                self._fetch_with_playwright(canonical_url), canonical_url
            )
        if product.brand_name.casefold() != "kidde":
            raise ValueError("parsed product brand is not Kidde")
        return product

    def _fetch(self, url: str) -> str:
        elapsed = time.monotonic() - self._last_request_at
        if elapsed < self.settings.kidde_request_delay_seconds:
            time.sleep(self.settings.kidde_request_delay_seconds - elapsed)
        try:
            response = self.session.get(url, timeout=self.settings.kidde_request_timeout_seconds)
            self._last_request_at = time.monotonic()
            if response.status_code in {401, 403, 429}:
                raise CollectionAccessError(
                    f"Kidde.com returned HTTP {response.status_code}; "
                    "stopping without attempting circumvention."
                )
            response.raise_for_status()
            if _looks_like_challenge(response.text):
                raise CollectionAccessError(
                    "Kidde.com returned a CAPTCHA or access challenge; stopping."
                )
            return response.text
        except requests.RequestException as exc:
            raise CollectionAccessError(f"Kidde.com request failed for {url}: {exc}") from exc

    def _fetch_with_playwright(self, url: str) -> str:
        try:
            from playwright.sync_api import sync_playwright

            with sync_playwright() as playwright:
                browser = playwright.chromium.launch(headless=True)
                try:
                    page = browser.new_page(user_agent=self.settings.kidde_user_agent)
                    page.goto(
                        url,
                        wait_until="domcontentloaded",
                        timeout=int(self.settings.kidde_request_timeout_seconds * 1000),
                    )
                    html = page.content()
                finally:
                    browser.close()
        except Exception as exc:
            raise CollectionAccessError(
                f"Opted-in Playwright rendering failed for {url}: {exc}"
            ) from exc
        if _looks_like_challenge(html):
            raise CollectionAccessError(
                "Kidde.com returned a CAPTCHA or access challenge in Playwright; stopping."
            )
        return html


def parse_kidde_product_page(html: str, page_url: str) -> CollectedProduct:
    canonical_url = normalize_kidde_product_url(page_url)
    soup = BeautifulSoup(html, "html.parser")
    product_data = _find_product_json_ld(soup)
    page_data = _extract_page_document(html)
    text = soup.get_text(" ", strip=True)

    title = _clean_text(page_data.get("c_consumerFriendlyName") or page_data.get("name"))
    title = title or _clean_text(product_data.get("name")) or _meta_title(soup)
    model_number = _clean_text(
        page_data.get("c_modelNumber")
        or page_data.get("id")
        or product_data.get("identifier")
        or product_data.get("mpn")
        or product_data.get("sku")
    )
    manufacturer_sku = _clean_text(page_data.get("c_sku") or product_data.get("sku"))
    if not manufacturer_sku:
        manufacturer_sku = _first_match(
            str(page_data.get("c_priceSpiderCode") or ""), r'ps-sku=["\']([^"\']+)["\']'
        )
    brand = _brand_name(product_data.get("brand")) or "Kidde"
    if not title or not model_number or brand.casefold() != "kidde":
        raise ValueError("missing a reliable Kidde product title, model identifier, or brand")

    category = _first_text(page_data.get("c_categories"))
    category = category or _clean_text(product_data.get("category")) or _breadcrumb_text(soup)
    description = _clean_text(
        product_data.get("description") or page_data.get("c_metaDescription")
    )
    family_name, family_confidence, family_evidence, family_review = map_kidde_family(
        page_data
    )
    images = product_data.get("image")
    image_url = images[0] if isinstance(images, list) and images else images
    image_url = _secure_url(_clean_text(image_url))
    product_version = _clean_text(page_data.get("c_productVersion"))
    support_links = _extract_support_links(page_data)

    return CollectedProduct(
        source_name="Kidde.com",
        brand_name="Kidde",
        title=title,
        url=canonical_url,
        source_product_id=model_number,
        model_number=model_number,
        manufacturer_sku=manufacturer_sku,
        gtin=_first_present(product_data, "gtin14", "gtin13", "gtin12", "gtin8"),
        category_text=category,
        description=description,
        availability_status=_availability(product_version, text),
        lifecycle_status=_lifecycle(product_version, text),
        image_url=image_url,
        specifications=_extract_specifications(page_data, soup),
        features=_extract_features(page_data),
        product_family_name=family_name,
        product_family_confidence=family_confidence,
        product_family_evidence=family_evidence,
        family_mapping_review_reason=family_review,
        raw_metadata={
            "collector_name": "kidde_product_catalog",
            "structured_source": "Kidde page payload and Schema.org Product JSON-LD",
            "product_version": product_version,
            "manufacturer_product_line": page_data.get("c_productLine"),
            "support_links": support_links,
            "source_identifier": model_number,
        },
    )


def map_kidde_family(
    page_data: dict[str, Any],
) -> tuple[str | None, Decimal | None, str | None, str | None]:
    raw = page_data.get("c_productLine")
    values = raw if isinstance(raw, list) else [raw] if raw is not None else []
    cleaned = [_clean_text(value) for value in values]
    cleaned = [value for value in cleaned if value]
    if not cleaned:
        return None, None, None, None
    aliases = {
        "detect": "Iris / Detect",
        "iris": "Iris / Detect",
        "iris / detect": "Iris / Detect",
        "iris/detect": "Iris / Detect",
        "legacy": "Legacy",
        "tulip": "Tulip",
        "zinnia": "Zinnia",
        "theo": "Theo",
    }
    mapped = {aliases[value.casefold()] for value in cleaned if value.casefold() in aliases}
    unknown = [value for value in cleaned if value.casefold() not in aliases]
    if unknown:
        return None, None, None, f"unrecognized explicit Kidde product line: {', '.join(unknown)}"
    if len(mapped) != 1:
        return None, None, None, f"ambiguous explicit Kidde product lines: {', '.join(cleaned)}"
    family_name = next(iter(mapped))
    evidence = f"Kidde.com structured product line: {', '.join(cleaned)}"
    return family_name, Decimal("1.0"), evidence, None


def _extract_page_document(html: str) -> dict[str, Any]:
    match = re.search(
        r'pageProps:\s*JSON\.parse\(decodeURIComponent\("(.*?)"\)\)', html, re.DOTALL
    )
    if not match:
        return {}
    try:
        payload = json.loads(unquote(match.group(1)))
    except (json.JSONDecodeError, ValueError):
        return {}
    document = payload.get("document") if isinstance(payload, dict) else None
    return document if isinstance(document, dict) else {}


def _find_product_json_ld(soup: BeautifulSoup) -> dict[str, Any]:
    for script in soup.select('script[type="application/ld+json"]'):
        try:
            payload = json.loads(script.string or script.get_text())
        except (json.JSONDecodeError, TypeError):
            continue
        products = _walk_json_ld(payload)
        if products:
            return products[0]
    return {}


def _walk_json_ld(value: Any) -> list[dict[str, Any]]:
    if isinstance(value, list):
        return [item for value_item in value for item in _walk_json_ld(value_item)]
    if not isinstance(value, dict):
        return []
    types = value.get("@type")
    found = [value] if types == "Product" or isinstance(types, list) and "Product" in types else []
    for key in ("@graph", "mainEntity", "itemListElement"):
        if key in value:
            found.extend(_walk_json_ld(value[key]))
    return found


def _extract_specifications(
    page_data: dict[str, Any], soup: BeautifulSoup
) -> list[ProductSpecification]:
    results: list[ProductSpecification] = []
    structured = page_data.get("c_specifications")
    if isinstance(structured, dict):
        for name, value in structured.items():
            rendered = _clean_text(value)
            if rendered:
                results.append(ProductSpecification(name=_display_name(name), value=rendered))
    if not results:
        for row in soup.select("table tr"):
            cells = [_clean_text(cell.get_text(" ", strip=True)) for cell in row.select("th,td")]
            if len(cells) >= 2 and cells[0] and cells[1]:
                results.append(ProductSpecification(name=cells[0], value=cells[1]))
    return results[:100]


def _extract_features(page_data: dict[str, Any]) -> list[str]:
    features: list[str] = []
    for item in page_data.get("c_featureBullets", []):
        value = _rich_text(item)
        if value and value not in features:
            features.append(value)
    legacy = page_data.get("c_legacyProductKeyFeatures")
    if isinstance(legacy, dict):
        for item in legacy.get("bullets", []):
            value = _clean_text(item)
            if value and value not in features:
                features.append(value)
    for item in page_data.get("c_keyBenefits", []):
        if isinstance(item, dict):
            value = ": ".join(
                part for part in (_clean_text(item.get("title")), _clean_text(item.get("subtitle"))) if part
            )
            if value and value not in features:
                features.append(value)
    return features[:50]


def _extract_support_links(page_data: dict[str, Any]) -> list[dict[str, str]]:
    install = page_data.get("c_installVideo")
    links = install.get("cTA", []) if isinstance(install, dict) else []
    result: list[dict[str, str]] = []
    for item in links:
        if not isinstance(item, dict):
            continue
        label = _clean_text(item.get("label"))
        url = _secure_url(_clean_text(item.get("link")))
        if label and url and url.startswith("https://"):
            result.append({"label": label, "url": url})
    return result[:30]


def _rich_text(value: Any) -> str | None:
    if isinstance(value, dict):
        value = value.get("html")
    if value is None:
        return None
    return _clean_text(BeautifulSoup(unescape(str(value)), "html.parser").get_text(" ", strip=True))


def _availability(product_version: str | None, page_text: str) -> AvailabilityStatus:
    if (product_version or "").casefold() == "discontinued":
        return AvailabilityStatus.DISCONTINUED
    if "this product has been discontinued" in page_text.casefold():
        return AvailabilityStatus.DISCONTINUED
    return AvailabilityStatus.UNKNOWN


def _lifecycle(product_version: str | None, page_text: str) -> ProductLifecycleStatus:
    if (product_version or "").casefold() == "discontinued":
        return ProductLifecycleStatus.DISCONTINUED
    if "this product has been discontinued" in page_text.casefold():
        return ProductLifecycleStatus.DISCONTINUED
    if (product_version or "").casefold() == "current":
        return ProductLifecycleStatus.CURRENT
    return ProductLifecycleStatus.UNKNOWN


def _display_name(value: str) -> str:
    known = {
        "audioAlarm": "Audio Alarm",
        "humidityRange": "Humidity Range",
        "interconnects": "Interconnects",
        "powerSource": "Power Source",
        "sensors": "Sensors",
        "temperatureRange": "Temperature Range",
    }
    return known.get(value, re.sub(r"(?<!^)(?=[A-Z])", " ", value).replace("_", " ").title())


def _brand_name(value: Any) -> str | None:
    return _clean_text(value.get("name")) if isinstance(value, dict) else _clean_text(value)


def _meta_title(soup: BeautifulSoup) -> str | None:
    tag = soup.select_one('meta[property="og:title"]')
    value = _clean_text(tag.get("content")) if tag else None
    return re.sub(r"\s+[A-Za-z0-9._/-]+\s*\|\s*Kidde$", "", value or "") or None


def _breadcrumb_text(soup: BeautifulSoup) -> str | None:
    values = [_clean_text(item.get_text(" ", strip=True)) for item in soup.select("nav a")]
    return " > ".join(value for value in values if value) or None


def _first_text(value: Any) -> str | None:
    if isinstance(value, list):
        return _clean_text(value[0]) if value else None
    return _clean_text(value)


def _first_present(value: dict[str, Any], *keys: str) -> str | None:
    for key in keys:
        candidate = _clean_text(value.get(key))
        if candidate:
            return candidate
    return None


def _first_match(value: str, pattern: str) -> str | None:
    match = re.search(pattern, value, re.IGNORECASE)
    return _clean_text(match.group(1)) if match else None


def _secure_url(value: str | None) -> str | None:
    return f"https://{value[7:]}" if value and value.startswith("http://") else value


def _clean_text(value: Any) -> str | None:
    if value is None:
        return None
    cleaned = re.sub(r"\s+", " ", str(value)).strip()
    return cleaned or None


def _looks_like_challenge(html: str) -> bool:
    text = html.casefold()
    return any(
        marker in text
        for marker in ("captcha", "verify you are human", "access denied", "cf-chl-captcha")
    )
