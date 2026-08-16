from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from src.collectors.discovery import (
    DiscoveryError,
    FallbackProductUrlDiscovery,
    InvalidDiscoveryUrl,
    ProductUrlDiscoveryStrategy,
    UrlFileDiscovery,
)
from src.collectors.lowes import CollectionAccessError
from src.collectors.lowes_discovery import (
    AgentReachExaDiscovery,
    LowesCategoryPageDiscovery,
    normalize_lowes_product_url,
)


VALID_URL = "https://www.lowes.com/pd/First-Alert-Smoke-Alarm/5014520147"


class _FixedDiscovery(ProductUrlDiscoveryStrategy):
    def __init__(self, name: str, result: list[str] | None = None, error: str | None = None) -> None:
        self.name = name
        self.result = result or []
        self.error = error
        self.calls = 0

    def discover(self, max_products: int | None = None) -> list[str]:
        self.calls += 1
        if self.error:
            raise DiscoveryError(self.error)
        return self.result[:max_products] if max_products is not None else self.result


class DiscoveryTests(unittest.TestCase):
    def test_url_file_normalizes_and_deduplicates(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "urls.txt"
            path.write_text(
                "\n".join(
                    (
                        "# reviewed URLs",
                        "http://lowes.com/pd/First-Alert-Smoke-Alarm/5014520147?store=1",
                        "https://www.lowes.com/pd/First-Alert-Smoke-Alarm/5014520147#reviews",
                    )
                ),
                encoding="utf-8",
            )
            urls = UrlFileDiscovery(path, normalize_lowes_product_url).discover()
        self.assertEqual(urls, [VALID_URL])

    def test_url_file_rejects_unrelated_or_non_product_urls(self) -> None:
        for value in (
            "https://example.com/pd/First-Alert/123",
            "https://www.lowes.com/pl/fire-safety/first-alert/123",
            "https://evil.lowes.com/pd/First-Alert/123",
        ):
            with self.subTest(value=value), tempfile.TemporaryDirectory() as directory:
                path = Path(directory) / "urls.txt"
                path.write_text(value, encoding="utf-8")
                with self.assertRaises(InvalidDiscoveryUrl):
                    UrlFileDiscovery(path, normalize_lowes_product_url).discover()

    def test_url_file_validates_all_lines_even_after_limit(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "urls.txt"
            path.write_text(f"{VALID_URL}\nhttps://example.com/pd/unrelated/123\n", encoding="utf-8")
            with self.assertRaises(InvalidDiscoveryUrl):
                UrlFileDiscovery(path, normalize_lowes_product_url).discover(max_products=1)

    def test_fallback_uses_next_strategy_after_safe_failure(self) -> None:
        first = _FixedDiscovery("external_search", error="temporarily unavailable")
        second = _FixedDiscovery("manual_urls", result=[VALID_URL])
        discovery = FallbackProductUrlDiscovery((first, second))
        self.assertEqual(discovery.discover(), [VALID_URL])
        self.assertEqual((first.calls, second.calls), (1, 1))

    def test_category_403_falls_back_without_retrying(self) -> None:
        calls: list[str] = []

        def forbidden(url: str) -> str:
            calls.append(url)
            raise CollectionAccessError(
                "Lowe's returned HTTP 403; stopping without attempting circumvention."
            )

        category = LowesCategoryPageDiscovery(
            forbidden, category_urls=("https://www.lowes.com/pl/first-alert",)
        )
        manual = _FixedDiscovery("manual_urls", result=[VALID_URL])
        discovery = FallbackProductUrlDiscovery((category, manual))

        self.assertEqual(discovery.discover(), [VALID_URL])
        self.assertEqual(len(calls), 1)
        self.assertEqual(manual.calls, 1)

    def test_agent_reach_exa_is_optional_when_backend_is_missing(self) -> None:
        discovery = AgentReachExaDiscovery(executable_finder=lambda _: None)
        with self.assertRaisesRegex(DiscoveryError, "requires mcporter"):
            discovery.discover(max_products=10)


if __name__ == "__main__":
    unittest.main()
