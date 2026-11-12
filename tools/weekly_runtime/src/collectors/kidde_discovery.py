from __future__ import annotations

import json
import re
import shutil
import subprocess
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urljoin, urlsplit, urlunsplit

from bs4 import BeautifulSoup

from src.collectors.discovery import DiscoveryError, ProductUrlDiscoveryStrategy


DEFAULT_KIDDE_CATEGORY_URLS = (
    "https://www.kidde.com/products/smoke-alarms",
    "https://www.kidde.com/products/carbon-monoxide-alarms",
    "https://www.kidde.com/products/combo-alarms",
    "https://www.kidde.com/products/fire-extinguishers",
    "https://www.kidde.com/products/safety-accessories",
    "https://www.kidde.com/products/key-security",
    "https://www.kidde.com/products/smart",
    "https://www.kidde.com/products/discontinued",
)
DEFAULT_KIDDE_INDEX_URLS = ("https://www.kidde.com/products",)
DEFAULT_KIDDE_SITEMAP_URLS = ("https://www.kidde.com/sitemap.xml",)

_KIDDE_HOSTS = {"kidde.com", "www.kidde.com"}
_CURRENT_PRODUCT_PATH = re.compile(r"^/products/[^/]+/[^/]+$", re.IGNORECASE)
_LEGACY_PRODUCT_PATH = re.compile(
    r"^/home-safety/en/us/products/(?:fire-safety|smart-home)/(?:[^/]+/){1,3}[^/]+$",
    re.IGNORECASE,
)
_PUBLIC_URL = re.compile(r"https?://(?:www\.)?kidde\.com/[^\s<>'\"]+", re.IGNORECASE)


@dataclass(frozen=True)
class KiddeDiscoverySource:
    strategy: str
    source_page: str
    discovered_at: str
    category_hint: str | None = None


@dataclass
class KiddeDiscoveredUrl:
    url: str
    sources: list[KiddeDiscoverySource] = field(default_factory=list)


@dataclass(frozen=True)
class KiddeDiscoveryIssue:
    strategy: str
    source_page: str
    reason: str
    category_hint: str | None = None


@dataclass
class KiddeUnifiedDiscoveryResult:
    urls: dict[str, KiddeDiscoveredUrl] = field(default_factory=dict)
    issues: list[KiddeDiscoveryIssue] = field(default_factory=list)
    pages_visited: list[str] = field(default_factory=list)
    category_pages_attempted: list[str] = field(default_factory=list)
    pagination_links_discovered: list[str] = field(default_factory=list)
    pagination_pages_visited: list[str] = field(default_factory=list)
    duplicate_normalized_urls_suppressed: int = 0
    stopped_for_access_restriction: bool = False

    def add(self, url: str, source: KiddeDiscoverySource) -> None:
        entry = self.urls.get(url)
        if entry is None:
            entry = KiddeDiscoveredUrl(url=url)
            self.urls[url] = entry
        elif any(
            existing.strategy == source.strategy
            and existing.source_page == source.source_page
            and existing.category_hint == source.category_hint
            for existing in entry.sources
        ):
            self.duplicate_normalized_urls_suppressed += 1
            return
        else:
            self.duplicate_normalized_urls_suppressed += 1
        entry.sources.append(source)


def normalize_kidde_product_url(value: str) -> str:
    parts = urlsplit(value.strip())
    if parts.scheme.casefold() not in {"http", "https"}:
        raise ValueError("URL must use public HTTP or HTTPS")
    if parts.username or parts.password or parts.port:
        raise ValueError("URL must not contain credentials or a custom port")
    if (parts.hostname or "").casefold() not in _KIDDE_HOSTS:
        raise ValueError("URL host must be kidde.com or www.kidde.com")
    path = re.sub(r"/+", "/", parts.path).rstrip("/")
    if not (_CURRENT_PRODUCT_PATH.fullmatch(path) or _LEGACY_PRODUCT_PATH.fullmatch(path)):
        raise ValueError("URL must match a public Kidde product-detail path")
    return urlunsplit(("https", "www.kidde.com", path, "", ""))


def extract_kidde_product_urls(value: str, max_products: int | None = None) -> list[str]:
    urls: dict[str, None] = {}
    for match in _PUBLIC_URL.finditer(value):
        candidate = match.group(0).rstrip(".,);]}")
        try:
            url = normalize_kidde_product_url(candidate)
        except ValueError:
            continue
        urls[url] = None
        if max_products is not None and len(urls) >= max_products:
            break
    return list(urls)


class KiddeUnifiedCatalogDiscovery:
    """Union public Kidde discovery sources while retaining URL provenance."""

    def __init__(
        self,
        fetch: Callable[[str], str],
        index_urls: Iterable[str] = DEFAULT_KIDDE_INDEX_URLS,
        category_urls: Iterable[str] = DEFAULT_KIDDE_CATEGORY_URLS,
        sitemap_urls: Iterable[str] = DEFAULT_KIDDE_SITEMAP_URLS,
        reviewed_url_file: Path | None = None,
        additional_strategies: Iterable[ProductUrlDiscoveryStrategy] = (),
        max_pages_per_category: int = 10,
        max_sitemaps: int = 25,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        if max_pages_per_category < 1:
            raise ValueError("max_pages_per_category must be at least 1")
        if max_sitemaps < 1:
            raise ValueError("max_sitemaps must be at least 1")
        self.fetch = fetch
        self.index_urls = tuple(index_urls)
        self.category_urls = tuple(category_urls)
        self.sitemap_urls = tuple(sitemap_urls)
        self.reviewed_url_file = reviewed_url_file
        self.additional_strategies = tuple(additional_strategies)
        self.max_pages_per_category = max_pages_per_category
        self.max_sitemaps = max_sitemaps
        self.clock = clock or (lambda: datetime.now(timezone.utc))

    def discover(self, max_products: int | None = None) -> KiddeUnifiedDiscoveryResult:
        result = KiddeUnifiedDiscoveryResult()
        self._discover_reviewed_urls(result)
        self._discover_categories(result)
        if not result.stopped_for_access_restriction:
            self._discover_sitemaps(result)
        if not result.stopped_for_access_restriction:
            self._discover_additional(result, max_products=max_products)
        return result

    def _now(self) -> str:
        return self.clock().astimezone(timezone.utc).isoformat().replace("+00:00", "Z")

    def _discover_reviewed_urls(self, result: KiddeUnifiedDiscoveryResult) -> None:
        if self.reviewed_url_file is None:
            return
        try:
            lines = self.reviewed_url_file.read_text(encoding="utf-8").splitlines()
        except OSError as exc:
            result.issues.append(
                KiddeDiscoveryIssue("reviewed_url_file", str(self.reviewed_url_file), str(exc))
            )
            return
        for line_number, line in enumerate(lines, start=1):
            value = line.strip()
            if not value or value.startswith("#"):
                continue
            source_page = f"{self.reviewed_url_file}:{line_number}"
            try:
                url = normalize_kidde_product_url(value)
            except (TypeError, ValueError) as exc:
                result.issues.append(
                    KiddeDiscoveryIssue("reviewed_url_file", source_page, str(exc))
                )
                continue
            result.add(
                url,
                KiddeDiscoverySource("reviewed_url_file", source_page, self._now()),
            )

    def _discover_categories(self, result: KiddeUnifiedDiscoveryResult) -> None:
        category_urls = dict.fromkeys(self.category_urls)
        for index_url in self.index_urls:
            if result.stopped_for_access_restriction:
                break
            index_key = _normalize_public_kidde_page(index_url)
            try:
                html = self.fetch(index_key)
            except Exception as exc:
                result.issues.append(
                    KiddeDiscoveryIssue("kidde_catalog_index", index_key, str(exc))
                )
                if _is_access_restriction(exc):
                    result.stopped_for_access_restriction = True
                continue
            result.pages_visited.append(index_key)
            soup = BeautifulSoup(html, "html.parser")
            for anchor in soup.select('a[href*="/products/"]'):
                href = anchor.get("href")
                if not isinstance(href, str):
                    continue
                candidate = urljoin(index_key, href)
                try:
                    product_url = normalize_kidde_product_url(candidate)
                except ValueError:
                    try:
                        category_url = _normalize_kidde_category_url(candidate)
                    except ValueError:
                        continue
                    category_urls[category_url] = None
                    continue
                result.add(
                    product_url,
                    KiddeDiscoverySource(
                        "kidde_catalog_index",
                        index_key,
                        self._now(),
                        _product_category_hint(product_url),
                    ),
                )

        for category_url in category_urls:
            if result.stopped_for_access_restriction:
                break
            result.category_pages_attempted.append(category_url)
            category_hint = _category_hint(category_url)
            queue = [category_url]
            visited: set[str] = set()
            while queue and len(visited) < self.max_pages_per_category:
                page_url = queue.pop(0)
                page_key = _normalize_public_kidde_page(page_url)
                if page_key in visited:
                    continue
                visited.add(page_key)
                try:
                    html = self.fetch(page_key)
                except Exception as exc:
                    result.issues.append(
                        KiddeDiscoveryIssue(
                            "kidde_category_pages", page_key, str(exc), category_hint
                        )
                    )
                    if _is_access_restriction(exc):
                        result.stopped_for_access_restriction = True
                    break
                result.pages_visited.append(page_key)
                if page_key != category_url:
                    result.pagination_pages_visited.append(page_key)
                soup = BeautifulSoup(html, "html.parser")
                for anchor in soup.select('a[href*="/products/"]'):
                    href = anchor.get("href")
                    if not isinstance(href, str):
                        continue
                    try:
                        url = normalize_kidde_product_url(urljoin(page_key, href))
                    except ValueError:
                        continue
                    result.add(
                        url,
                        KiddeDiscoverySource(
                            "kidde_category_pages", page_key, self._now(), category_hint
                        ),
                    )
                pagination_links = _pagination_links(soup, page_key, category_url)
                for next_url in pagination_links:
                    if next_url not in result.pagination_links_discovered:
                        result.pagination_links_discovered.append(next_url)
                    if next_url not in visited and next_url not in queue:
                        queue.append(next_url)
            if queue and len(visited) >= self.max_pages_per_category:
                result.issues.append(
                    KiddeDiscoveryIssue(
                        "kidde_category_pages",
                        category_url,
                        f"pagination stopped at max page limit {self.max_pages_per_category}",
                        category_hint,
                    )
                )

    def _discover_sitemaps(self, result: KiddeUnifiedDiscoveryResult) -> None:
        queue = list(self.sitemap_urls)
        visited: set[str] = set()
        while queue and len(visited) < self.max_sitemaps:
            sitemap_url = queue.pop(0)
            sitemap_key = _normalize_public_kidde_page(sitemap_url)
            if sitemap_key in visited:
                continue
            visited.add(sitemap_key)
            try:
                document = self.fetch(sitemap_key)
            except Exception as exc:
                result.issues.append(
                    KiddeDiscoveryIssue("kidde_sitemap", sitemap_key, str(exc))
                )
                if _is_access_restriction(exc):
                    result.stopped_for_access_restriction = True
                    return
                continue
            result.pages_visited.append(sitemap_key)
            locations = re.findall(r"<loc>\s*(.*?)\s*</loc>", document, re.IGNORECASE)
            is_index = bool(re.search(r"<\s*sitemapindex\b", document, re.IGNORECASE))
            for location in locations:
                location = unescape_xml(location.strip())
                try:
                    url = normalize_kidde_product_url(location)
                except (TypeError, ValueError):
                    if is_index and _is_safe_sitemap_url(location):
                        child = _normalize_public_kidde_page(location)
                        if child not in visited and child not in queue:
                            queue.append(child)
                    continue
                result.add(
                    url,
                    KiddeDiscoverySource("kidde_sitemap", sitemap_key, self._now()),
                )
        if queue:
            result.issues.append(
                KiddeDiscoveryIssue(
                    "kidde_sitemap",
                    self.sitemap_urls[0] if self.sitemap_urls else "",
                    f"sitemap traversal stopped at max sitemap limit {self.max_sitemaps}",
                )
            )

    def _discover_additional(
        self, result: KiddeUnifiedDiscoveryResult, max_products: int | None
    ) -> None:
        for strategy in self.additional_strategies:
            try:
                urls = strategy.discover(max_products=max_products)
            except DiscoveryError as exc:
                result.issues.append(KiddeDiscoveryIssue(strategy.name, strategy.name, str(exc)))
                continue
            for candidate in urls:
                try:
                    url = normalize_kidde_product_url(candidate)
                except (TypeError, ValueError) as exc:
                    result.issues.append(
                        KiddeDiscoveryIssue(strategy.name, strategy.name, str(exc))
                    )
                    continue
                result.add(
                    url,
                    KiddeDiscoverySource(strategy.name, strategy.name, self._now()),
                )


def _normalize_public_kidde_page(value: str) -> str:
    parts = urlsplit(value.strip())
    if parts.scheme.casefold() not in {"http", "https"}:
        raise ValueError("page URL must use public HTTP or HTTPS")
    if parts.username or parts.password or parts.port:
        raise ValueError("page URL must not contain credentials or a custom port")
    if (parts.hostname or "").casefold() not in _KIDDE_HOSTS:
        raise ValueError("page URL must be on kidde.com")
    path = re.sub(r"/+", "/", parts.path) or "/"
    return urlunsplit(("https", "www.kidde.com", path, parts.query, ""))


def _normalize_kidde_category_url(value: str) -> str:
    normalized = _normalize_public_kidde_page(value)
    parts = urlsplit(normalized)
    path = parts.path.rstrip("/")
    if not re.fullmatch(r"/products/[^/]+", path, re.IGNORECASE):
        raise ValueError("URL is not a Kidde product category page")
    return urlunsplit((parts.scheme, parts.netloc, path, "", ""))


def _pagination_links(
    soup: BeautifulSoup, page_url: str, category_url: str
) -> list[str]:
    category_path = urlsplit(category_url).path.rstrip("/")
    results: dict[str, None] = {}
    for anchor in soup.select("a[href]"):
        href = anchor.get("href")
        if not isinstance(href, str):
            continue
        rel = " ".join(anchor.get("rel", []))
        label = " ".join(
            str(value or "")
            for value in (
                anchor.get_text(" ", strip=True),
                anchor.get("aria-label"),
                anchor.get("title"),
                " ".join(anchor.get("class", [])),
            )
        ).casefold()
        is_next = "next" in rel.casefold() or bool(re.search(r"\bnext\b|pagination", label))
        if not is_next:
            continue
        try:
            candidate = _normalize_public_kidde_page(urljoin(page_url, href))
        except ValueError:
            continue
        parts = urlsplit(candidate)
        if parts.path.rstrip("/") != category_path:
            continue
        results[candidate] = None
    return list(results)


def _category_hint(value: str) -> str:
    slug = urlsplit(value).path.rstrip("/").rsplit("/", 1)[-1]
    return slug.replace("-", " ").title()


def _product_category_hint(value: str) -> str:
    parts = urlsplit(value).path.rstrip("/").split("/")
    slug = parts[-2] if len(parts) >= 2 else "unknown"
    return slug.replace("-", " ").title()


def _is_safe_sitemap_url(value: str) -> bool:
    try:
        parts = urlsplit(value)
        return (
            parts.scheme.casefold() in {"http", "https"}
            and not parts.username
            and not parts.password
            and parts.port is None
            and (parts.hostname or "").casefold() in _KIDDE_HOSTS
            and (parts.path.casefold().endswith(".xml") or "sitemap" in parts.path.casefold())
        )
    except ValueError:
        return False


def _is_access_restriction(exc: Exception) -> bool:
    message = str(exc).casefold()
    return any(
        marker in message
        for marker in ("http 401", "http 403", "http 429", "captcha", "access challenge")
    )


def unescape_xml(value: str) -> str:
    return (
        value.replace("&amp;", "&")
        .replace("&lt;", "<")
        .replace("&gt;", ">")
        .replace("&quot;", '"')
        .replace("&apos;", "'")
    )


class KiddeCategoryPageDiscovery(ProductUrlDiscoveryStrategy):
    name = "kidde_category_pages"

    def __init__(
        self,
        fetch: Callable[[str], str],
        category_urls: Iterable[str] = DEFAULT_KIDDE_CATEGORY_URLS,
    ) -> None:
        self.fetch = fetch
        self.category_urls = tuple(category_urls)

    def discover(self, max_products: int | None = None) -> list[str]:
        discovered: dict[str, None] = {}
        for category_url in self.category_urls:
            try:
                html = self.fetch(category_url)
            except Exception as exc:
                raise DiscoveryError(str(exc)) from exc
            soup = BeautifulSoup(html, "html.parser")
            for anchor in soup.select('a[href*="/products/"]'):
                href = anchor.get("href")
                if not isinstance(href, str):
                    continue
                try:
                    url = normalize_kidde_product_url(urljoin(category_url, href))
                except ValueError:
                    continue
                discovered[url] = None
                if max_products is not None and len(discovered) >= max_products:
                    return list(discovered)
        return list(discovered)


class KiddeSitemapDiscovery(ProductUrlDiscoveryStrategy):
    name = "kidde_sitemap"

    def __init__(
        self,
        fetch: Callable[[str], str],
        sitemap_urls: Iterable[str] = DEFAULT_KIDDE_SITEMAP_URLS,
    ) -> None:
        self.fetch = fetch
        self.sitemap_urls = tuple(sitemap_urls)

    def discover(self, max_products: int | None = None) -> list[str]:
        discovered: dict[str, None] = {}
        for sitemap_url in self.sitemap_urls:
            try:
                document = self.fetch(sitemap_url)
            except Exception as exc:
                raise DiscoveryError(str(exc)) from exc
            locations = re.findall(r"<loc>\s*(.*?)\s*</loc>", document, re.IGNORECASE)
            for location in locations:
                try:
                    url = normalize_kidde_product_url(location)
                except ValueError:
                    continue
                discovered[url] = None
                if max_products is not None and len(discovered) >= max_products:
                    return list(discovered)
        return list(discovered)


class KiddeAgentReachDiscovery(ProductUrlDiscoveryStrategy):
    """Optional safe web discovery through Agent Reach's documented Exa backend."""

    name = "agent_reach_exa"
    query = 'site:kidde.com/products/ "Product ID" Kidde'

    def __init__(
        self,
        runner: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
        executable_finder: Callable[[str], str | None] = shutil.which,
    ) -> None:
        self.runner = runner
        self.executable_finder = executable_finder

    def discover(self, max_products: int | None = None) -> list[str]:
        executable = self.executable_finder("mcporter")
        if not executable:
            raise DiscoveryError("Agent Reach Exa discovery requires mcporter, which is unavailable")
        command = [
            executable,
            "call",
            "exa.web_search_exa",
            f"query={self.query}",
            f"numResults={max_products or 10}",
        ]
        try:
            result = self.runner(
                command, capture_output=True, text=True, timeout=60, check=False
            )
        except (OSError, subprocess.SubprocessError) as exc:
            raise DiscoveryError(f"Exa discovery failed safely: {exc}") from exc
        if result.returncode != 0:
            message = (result.stderr or result.stdout or "unknown error").strip()
            raise DiscoveryError(
                f"Exa discovery returned exit {result.returncode}: {message[:500]}"
            )
        output = result.stdout
        try:
            output = json.dumps(json.loads(output))
        except json.JSONDecodeError:
            pass
        return extract_kidde_product_urls(output, max_products=max_products)
