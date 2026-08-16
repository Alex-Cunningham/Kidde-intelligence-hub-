from __future__ import annotations

import json
import re
import shutil
import subprocess
from collections.abc import Callable, Iterable
from urllib.parse import urljoin, urlsplit, urlunsplit

from bs4 import BeautifulSoup

from src.collectors.discovery import DiscoveryError, ProductUrlDiscoveryStrategy

DEFAULT_LOWES_CATEGORY_URLS = (
    "https://www.lowes.com/pl/fire-safety/smoke-detectors/first-alert/4294722459-4294859767",
    "https://www.lowes.com/pl/fire-safety/carbon-monoxide-detectors/first-alert/4294722465-4294859767",
    "https://www.lowes.com/pl/fire-safety/combination-smoke-carbon-monoxide-detectors/first-alert/4294482104-4294859767",
    "https://www.lowes.com/pl/fire-safety/fire-extinguishers/first-alert/4294722473-4294859767",
)

_LOWES_HOSTS = {"lowes.com", "www.lowes.com"}
_PRODUCT_PATH = re.compile(r"^/pd/(?:[^/?#]+/)+\d+$", re.IGNORECASE)
_PUBLIC_URL = re.compile(r"https?://(?:www\.)?lowes\.com/pd/[^\s<>'\"]+", re.IGNORECASE)


def normalize_lowes_product_url(value: str) -> str:
    parts = urlsplit(value.strip())
    if parts.scheme.casefold() not in {"http", "https"}:
        raise ValueError("URL must use public HTTP or HTTPS")
    if parts.username or parts.password or parts.port:
        raise ValueError("URL must not contain credentials or a custom port")
    if (parts.hostname or "").casefold() not in _LOWES_HOSTS:
        raise ValueError("URL host must be lowes.com or www.lowes.com")
    path = re.sub(r"/+", "/", parts.path).rstrip("/")
    if not _PRODUCT_PATH.fullmatch(path):
        raise ValueError("URL must match Lowe's /pd/<product-name>/<numeric-id> pattern")
    return urlunsplit(("https", "www.lowes.com", path, "", ""))


def extract_lowes_product_urls(value: str, max_products: int | None = None) -> list[str]:
    urls: dict[str, None] = {}
    for match in _PUBLIC_URL.finditer(value):
        candidate = match.group(0).rstrip(".,);]}")
        try:
            url = normalize_lowes_product_url(candidate)
        except ValueError:
            continue
        urls[url] = None
        if max_products is not None and len(urls) >= max_products:
            break
    return list(urls)


class LowesCategoryPageDiscovery(ProductUrlDiscoveryStrategy):
    name = "lowes_category_pages"

    def __init__(
        self,
        fetch: Callable[[str], str],
        category_urls: Iterable[str] = DEFAULT_LOWES_CATEGORY_URLS,
    ) -> None:
        self.fetch = fetch
        self.category_urls = tuple(category_urls)

    def discover(self, max_products: int | None = None) -> list[str]:
        discovered: dict[str, None] = {}
        for category_url in self.category_urls:
            try:
                html = self.fetch(category_url)
            except Exception as exc:
                # Discovery access failures are recoverable at the strategy layer.
                # Product-page access errors remain fatal in the collector itself.
                raise DiscoveryError(str(exc)) from exc
            soup = BeautifulSoup(html, "html.parser")
            for anchor in soup.select('a[href*="/pd/"]'):
                href = anchor.get("href")
                if not isinstance(href, str):
                    continue
                try:
                    url = normalize_lowes_product_url(urljoin(category_url, href))
                except ValueError:
                    continue
                discovered[url] = None
                if max_products is not None and len(discovered) >= max_products:
                    return list(discovered)
        return list(discovered)


class AgentReachExaDiscovery(ProductUrlDiscoveryStrategy):
    """Optional adapter for Agent Reach's documented Exa/mcporter backend."""

    name = "agent_reach_exa"
    query = 'site:lowes.com/pd/ "First Alert"'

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
            raise DiscoveryError(
                "Agent Reach is installed, but its documented Exa backend requires mcporter, which is unavailable"
            )
        limit = max_products or 10
        command = [
            executable,
            "call",
            "exa.web_search_exa",
            f"query={self.query}",
            f"numResults={limit}",
        ]
        try:
            result = self.runner(
                command,
                capture_output=True,
                text=True,
                timeout=60,
                check=False,
            )
        except (OSError, subprocess.SubprocessError) as exc:
            raise DiscoveryError(f"Exa discovery command failed safely: {exc}") from exc
        if result.returncode != 0:
            message = (result.stderr or result.stdout or "unknown error").strip()
            raise DiscoveryError(f"Exa discovery returned exit {result.returncode}: {message[:500]}")
        # mcporter versions can emit JSON or formatted text. URL extraction is
        # deliberately narrow and accepts only validated Lowe's /pd/ URLs.
        output = result.stdout
        try:
            output = json.dumps(json.loads(output))
        except json.JSONDecodeError:
            pass
        return extract_lowes_product_urls(output, max_products=max_products)
