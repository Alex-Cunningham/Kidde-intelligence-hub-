from __future__ import annotations

import logging
from abc import ABC, abstractmethod
from collections.abc import Callable, Iterable
from pathlib import Path

LOGGER = logging.getLogger(__name__)


class DiscoveryError(RuntimeError):
    """A discovery strategy could not safely return usable product URLs."""


class InvalidDiscoveryUrl(DiscoveryError):
    """A supplied URL is outside the retailer's accepted product URL shape."""


class ProductUrlDiscoveryStrategy(ABC):
    """Reusable contract for retailer-specific or external URL discovery."""

    name: str

    @abstractmethod
    def discover(self, max_products: int | None = None) -> list[str]:
        """Return normalized product URLs without fetching product content."""


class FallbackProductUrlDiscovery(ProductUrlDiscoveryStrategy):
    """Try strategies in order and stop at the first non-empty result."""

    name = "fallback"

    def __init__(self, strategies: Iterable[ProductUrlDiscoveryStrategy]) -> None:
        self.strategies = tuple(strategies)

    def discover(self, max_products: int | None = None) -> list[str]:
        failures: list[str] = []
        for strategy in self.strategies:
            try:
                urls = strategy.discover(max_products=max_products)
            except DiscoveryError as exc:
                failures.append(f"{strategy.name}: {exc}")
                LOGGER.warning("Discovery strategy %s was unavailable: %s", strategy.name, exc)
                continue
            if urls:
                LOGGER.info("Discovery strategy %s returned %d product URLs", strategy.name, len(urls))
                return urls[:max_products] if max_products is not None else urls
            failures.append(f"{strategy.name}: no valid product URLs")
        detail = "; ".join(failures) or "no discovery strategies configured"
        raise DiscoveryError(f"All product URL discovery strategies were exhausted ({detail})")


class UrlFileDiscovery(ProductUrlDiscoveryStrategy):
    name = "url_file"

    def __init__(self, path: Path, normalize_url: Callable[[str], str]) -> None:
        self.path = path
        self.normalize_url = normalize_url

    def discover(self, max_products: int | None = None) -> list[str]:
        try:
            lines = self.path.read_text(encoding="utf-8").splitlines()
        except OSError as exc:
            raise DiscoveryError(f"could not read {self.path}: {exc}") from exc

        urls: dict[str, None] = {}
        invalid: list[str] = []
        for line_number, line in enumerate(lines, start=1):
            value = line.strip()
            if not value or value.startswith("#"):
                continue
            try:
                normalized = self.normalize_url(value)
            except (TypeError, ValueError) as exc:
                invalid.append(f"line {line_number}: {exc}")
                continue
            if max_products is None or len(urls) < max_products:
                urls[normalized] = None
        if invalid:
            raise InvalidDiscoveryUrl(
                f"{self.path} contains invalid product URLs ({'; '.join(invalid)})"
            )
        return list(urls)
