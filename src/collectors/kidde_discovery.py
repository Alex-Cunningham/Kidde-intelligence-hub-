from __future__ import annotations

import json
import re
import shutil
import subprocess
from collections.abc import Callable, Iterable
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
DEFAULT_KIDDE_SITEMAP_URLS = ("https://www.kidde.com/sitemap.xml",)

_KIDDE_HOSTS = {"kidde.com", "www.kidde.com"}
_CURRENT_PRODUCT_PATH = re.compile(
    r"^/products/(?:smoke-alarms|carbon-monoxide-alarms|combo-alarms|"
    r"fire-extinguishers|safety-accessories|key-security|smart)/[^/]+$",
    re.IGNORECASE,
)
_LEGACY_PRODUCT_PATH = re.compile(
    r"^/home-safety/en/us/products/(?:fire-safety|smart-home)/(?:[^/]+/){1,3}[^/]+$",
    re.IGNORECASE,
)
_PUBLIC_URL = re.compile(r"https?://(?:www\.)?kidde\.com/[^\s<>'\"]+", re.IGNORECASE)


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
