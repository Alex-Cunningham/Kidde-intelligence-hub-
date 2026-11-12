from __future__ import annotations

import json
import logging
import re
import time
from collections.abc import Iterable, Iterator
from decimal import Decimal, InvalidOperation
from typing import Any

import requests
from bs4 import BeautifulSoup

from config.settings import Settings
from src.collectors.base import ProductCollector
from src.collectors.discovery import (
    DiscoveryError,
    FallbackProductUrlDiscovery,
    ProductUrlDiscoveryStrategy,
)
from src.collectors.lowes_discovery import (
    DEFAULT_LOWES_CATEGORY_URLS,
    LowesCategoryPageDiscovery,
    normalize_lowes_product_url,
)
from src.collectors.filters import ProductSelectionPolicy
from src.models.products import AvailabilityStatus, CollectedProduct, ProductSpecification
from src.processing.normalization import canonicalize_lowes_url

LOGGER = logging.getLogger(__name__)


class CollectionAccessError(RuntimeError):
    """Raised when public collection is blocked or produces no reliable data."""


class LowesProductCollector(ProductCollector):
    source_name = "Lowe's"
    brand_name = "Multiple brands"
    collector_name = "lowes_product_catalog"
    collector_version = "1.0.0"

    def __init__(
        self,
        settings: Settings,
        additional_discovery_strategies: Iterable[ProductUrlDiscoveryStrategy] = (),
        discovery: ProductUrlDiscoveryStrategy | None = None,
        category_urls: Iterable[str] = DEFAULT_LOWES_CATEGORY_URLS,
        session: requests.Session | None = None,
        product_filter: ProductSelectionPolicy | None = None,
    ) -> None:
        self.settings = settings
        self.session = session or requests.Session()
        self.session.headers.update(
            {
                "User-Agent": settings.lowes_user_agent,
                "Accept": "text/html,application/xhtml+xml",
                "Accept-Language": "en-US,en;q=0.8",
            }
        )
        self._last_request_at = 0.0
        self.product_filter = product_filter or ProductSelectionPolicy()
        if self.product_filter.single_brand_name:
            self.brand_name = self.product_filter.single_brand_name
        self.discovery = discovery or FallbackProductUrlDiscovery(
            (
                LowesCategoryPageDiscovery(self._fetch, category_urls),
                *tuple(additional_discovery_strategies),
            )
        )

    def collect(self, max_products: int | None = None) -> Iterator[CollectedProduct]:
        try:
            product_urls = self.discovery.discover(max_products=max_products)
        except DiscoveryError as exc:
            raise CollectionAccessError(str(exc)) from exc
        validated_urls: dict[str, None] = {}
        for candidate in product_urls:
            try:
                validated_urls[normalize_lowes_product_url(candidate)] = None
            except (TypeError, ValueError) as exc:
                LOGGER.warning("Rejected unsafe or unrelated discovered URL %r: %s", candidate, exc)
        if not validated_urls:
            raise CollectionAccessError("Discovery returned no valid public Lowe's /pd/ product URLs")
        for url in list(validated_urls)[:max_products]:
            html = self._fetch(url)
            try:
                product = parse_lowes_product_page(html, url)
            except ValueError as exc:
                if not self.settings.lowes_use_playwright:
                    LOGGER.warning("Skipping unparseable Lowe's page %s: %s", url, exc)
                    continue
                LOGGER.info("Trying opted-in direct Playwright rendering for %s", url)
                product = parse_lowes_product_page(self._fetch_with_playwright(url), url)
            rejection = self.product_filter.rejection_reason(product)
            if rejection:
                LOGGER.warning("Skipping product at %s: %s", url, rejection)
                continue
            yield product

    def _fetch_with_playwright(self, url: str) -> str:
        try:
            from playwright.sync_api import sync_playwright

            with sync_playwright() as playwright:
                browser = playwright.chromium.launch(headless=True)
                try:
                    page = browser.new_page(user_agent=self.settings.lowes_user_agent)
                    page.goto(
                        url,
                        wait_until="domcontentloaded",
                        timeout=int(self.settings.lowes_request_timeout_seconds * 1000),
                    )
                    html = page.content()
                finally:
                    browser.close()
        except Exception as exc:
            raise CollectionAccessError(f"Opted-in Playwright rendering failed for {url}: {exc}") from exc
        if _looks_like_challenge(html):
            raise CollectionAccessError("Lowe's returned a CAPTCHA or access challenge in Playwright; stopping.")
        return html

    def _fetch(self, url: str) -> str:
        elapsed = time.monotonic() - self._last_request_at
        if elapsed < self.settings.lowes_request_delay_seconds:
            time.sleep(self.settings.lowes_request_delay_seconds - elapsed)
        try:
            response = self.session.get(url, timeout=self.settings.lowes_request_timeout_seconds)
            self._last_request_at = time.monotonic()
            if response.status_code in {401, 403, 429}:
                raise CollectionAccessError(
                    f"Lowe's returned HTTP {response.status_code}; stopping without attempting circumvention."
                )
            response.raise_for_status()
            if _looks_like_challenge(response.text):
                raise CollectionAccessError("Lowe's returned a CAPTCHA or access challenge; stopping.")
            return response.text
        except requests.RequestException as exc:
            raise CollectionAccessError(f"Lowe's request failed for {url}: {exc}") from exc


class LowesFirstAlertCollector(LowesProductCollector):
    """Backward-compatible single-brand adapter for the existing V1 command."""

    brand_name = "First Alert"
    collector_name = "lowes_first_alert"
    collector_version = "0.2.0"

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        if "product_filter" in kwargs:
            raise TypeError("LowesFirstAlertCollector owns its First Alert compatibility filter")
        super().__init__(
            *args,
            product_filter=ProductSelectionPolicy.for_brand("First Alert"),
            **kwargs,
        )
        self.brand_name = "First Alert"
        self.collector_name = "lowes_first_alert"
        self.collector_version = "0.2.0"


def parse_lowes_product_page(html: str, page_url: str) -> CollectedProduct:
    soup = BeautifulSoup(html, "html.parser")
    product_data = _find_product_json_ld(soup)
    text = soup.get_text(" ", strip=True)

    title = _clean_text(product_data.get("name")) or _meta_content(soup, "og:title")
    brand = _brand_name(product_data.get("brand")) or _extract_brand(text)
    if not title or not brand:
        raise ValueError("missing a reliable product title or brand")

    item_id = _first_match(text, r"Item\s*#\s*([A-Za-z0-9-]+)")
    model_id = _first_match(text, r"Model\s*#\s*([A-Za-z0-9._/-]+)")
    source_product_id = _clean_text(product_data.get("sku")) or item_id or _product_id_from_url(page_url)
    model_number = _clean_text(product_data.get("mpn")) or model_id
    offers = _first_mapping(product_data.get("offers"))
    aggregate = _mapping(product_data.get("aggregateRating"))
    images = product_data.get("image")
    image_url = images[0] if isinstance(images, list) and images else images

    price = _decimal(offers.get("price"))
    original_price = _extract_original_price(product_data, offers)
    if original_price is not None and price is not None and original_price <= price:
        original_price = None

    description = _clean_text(product_data.get("description"))
    category_text = _clean_text(product_data.get("category")) or _breadcrumb_text(soup)
    specifications = _extract_specifications(soup)
    features = _extract_features(soup)

    return CollectedProduct(
        source_name="Lowe's",
        brand_name=brand,
        title=title,
        url=canonicalize_lowes_url(page_url),
        source_product_id=source_product_id,
        retailer_item_id=item_id,
        retailer_model_id=model_id,
        model_number=model_number,
        manufacturer_sku=_clean_text(product_data.get("mpn")),
        gtin=_first_present(product_data, "gtin14", "gtin13", "gtin12", "gtin8"),
        category_text=category_text,
        description=description,
        price=price,
        original_price=original_price,
        currency_code=_clean_text(offers.get("priceCurrency")) or "USD",
        rating=_decimal(aggregate.get("ratingValue")),
        rating_scale=_decimal(aggregate.get("bestRating")) or Decimal("5"),
        review_count=_integer(aggregate.get("reviewCount") or aggregate.get("ratingCount")),
        availability_status=_availability(offers.get("availability"), text),
        image_url=image_url,
        specifications=specifications,
        features=features,
        raw_metadata={"json_ld": product_data, "collector_name": "lowes_product_catalog"},
    )


def _find_product_json_ld(soup: BeautifulSoup) -> dict[str, Any]:
    candidates: list[dict[str, Any]] = []
    for script in soup.select('script[type="application/ld+json"]'):
        try:
            payload = json.loads(script.string or script.get_text())
        except (json.JSONDecodeError, TypeError):
            continue
        candidates.extend(_walk_json_ld(payload))
    return candidates[0] if candidates else {}


def _walk_json_ld(value: Any) -> list[dict[str, Any]]:
    if isinstance(value, list):
        return [item for value in value for item in _walk_json_ld(item)]
    if not isinstance(value, dict):
        return []
    found = [value] if value.get("@type") == "Product" or "Product" in (value.get("@type") or []) else []
    for key in ("@graph", "mainEntity", "itemListElement"):
        if key in value:
            found.extend(_walk_json_ld(value[key]))
    return found


def _extract_specifications(soup: BeautifulSoup) -> list[ProductSpecification]:
    result: list[ProductSpecification] = []
    for row in soup.select("table tr"):
        cells = [_clean_text(cell.get_text(" ", strip=True)) for cell in row.select("th,td")]
        if len(cells) >= 2 and cells[0] and cells[1]:
            result.append(ProductSpecification(name=cells[0], value=cells[1]))
    for term in soup.select("dl dt"):
        value = term.find_next_sibling("dd")
        if value:
            name_text = _clean_text(term.get_text(" ", strip=True))
            value_text = _clean_text(value.get_text(" ", strip=True))
            if name_text and value_text:
                result.append(ProductSpecification(name=name_text, value=value_text))
    return result[:100]


def _extract_features(soup: BeautifulSoup) -> list[str]:
    headings = soup.find_all(re.compile("^h[1-6]$"), string=re.compile(r"features|overview", re.I))
    features: list[str] = []
    for heading in headings:
        container = heading.find_next_sibling()
        for item in container.select("li") if container else []:
            value = _clean_text(item.get_text(" ", strip=True))
            if value and value not in features:
                features.append(value)
    return features[:50]


def _availability(value: Any, page_text: str) -> AvailabilityStatus:
    normalized = str(value or "").casefold()
    if "instock" in normalized:
        return AvailabilityStatus.IN_STOCK
    if "outofstock" in normalized:
        return AvailabilityStatus.OUT_OF_STOCK
    if "preorder" in normalized:
        return AvailabilityStatus.PREORDER
    if "no longer sold" in page_text.casefold():
        return AvailabilityStatus.DISCONTINUED
    return AvailabilityStatus.UNKNOWN


def _looks_like_challenge(html: str) -> bool:
    text = html.casefold()
    return any(marker in text for marker in ("captcha", "verify you are human", "access denied"))


def _mapping(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _first_mapping(value: Any) -> dict[str, Any]:
    if isinstance(value, list):
        return _mapping(value[0]) if value else {}
    return _mapping(value)


def _brand_name(value: Any) -> str | None:
    return _clean_text(value.get("name")) if isinstance(value, dict) else _clean_text(value)


def _extract_brand(text: str) -> str | None:
    return "First Alert" if re.search(r"\bFirst Alert\b", text, re.I) else None


def _meta_content(soup: BeautifulSoup, property_name: str) -> str | None:
    tag = soup.select_one(f'meta[property="{property_name}"]')
    return _clean_text(tag.get("content")) if tag else None


def _breadcrumb_text(soup: BeautifulSoup) -> str | None:
    crumbs = [_clean_text(item.get_text(" ", strip=True)) for item in soup.select("nav a, [aria-label*=readcrumb] a")]
    return " > ".join(item for item in crumbs if item) or None


def _extract_original_price(product: dict[str, Any], offers: dict[str, Any]) -> Decimal | None:
    for key in ("highPrice", "listPrice", "originalPrice", "wasPrice"):
        value = _decimal(offers.get(key) or product.get(key))
        if value is not None:
            return value
    return None


def _first_present(value: dict[str, Any], *keys: str) -> str | None:
    for key in keys:
        candidate = _clean_text(value.get(key))
        if candidate:
            return candidate
    return None


def _first_match(value: str, pattern: str) -> str | None:
    match = re.search(pattern, value, re.I)
    return match.group(1) if match else None


def _product_id_from_url(url: str) -> str | None:
    return _first_match(url, r"/(\d+)(?:[/?#]|$)")


def _clean_text(value: Any) -> str | None:
    if value is None:
        return None
    cleaned = re.sub(r"\s+", " ", str(value)).strip()
    return cleaned or None


def _decimal(value: Any) -> Decimal | None:
    if value is None or value == "":
        return None
    try:
        return Decimal(re.sub(r"[^0-9.-]", "", str(value)))
    except InvalidOperation:
        return None


def _integer(value: Any) -> int | None:
    decimal_value = _decimal(value)
    return int(decimal_value) if decimal_value is not None else None
