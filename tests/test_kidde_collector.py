from __future__ import annotations

import json
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from urllib.parse import quote

from scripts.collect_kidde_products import main
from src.collectors.discovery import FallbackProductUrlDiscovery, ProductUrlDiscoveryStrategy
from src.collectors.kidde import KiddeProductCollector, map_kidde_family, parse_kidde_product_page
from src.collectors.kidde_discovery import (
    KiddeCategoryPageDiscovery,
    KiddeSitemapDiscovery,
    normalize_kidde_product_url,
)
from src.collectors.lowes import CollectionAccessError
from src.models.products import AvailabilityStatus, ProductLifecycleStatus
from src.processing.normalization import normalize_product, normalize_specification_name


PRODUCT_URL = "https://www.kidde.com/products/smoke-alarms/smoke-alarm-aa-battery-powered"
DOCUMENT = {
    "id": "20SDR",
    "name": "Smoke Alarm, AA Battery Powered",
    "c_consumerFriendlyName": "Smoke Alarm, AA Battery Powered",
    "c_modelNumber": "20SDR",
    "c_priceSpiderCode": "<div class=\"ps-widget\" ps-sku=\"20SDR\"></div>",
    "c_categories": ["Smoke Alarm"],
    "c_metaDescription": (
        "Cutting edge technology sends fast alerts and enhanced sensing reduces false alarms."
    ),
    "c_productLine": "DETECT",
    "c_productVersion": "CURRENT",
    "c_featureBullets": [
        {"html": "<p><strong>2 AA Replaceable Batteries:</strong> Provides backup power.</p>"}
    ],
    "c_keyBenefits": [
        {"title": "Reduced Nuisance Alarms", "subtitle": "Reduces cooking alarms."}
    ],
    "c_specifications": {
        "audioAlarm": "85dB at 10ft",
        "powerSource": "2 AA battery operated",
        "sensors": "Smoke Sensor: Photoelectric",
    },
    "c_installVideo": {
        "cTA": [
            {
                "label": "Product Data Sheet",
                "link": "https://brand.kidde.com/m/635c5080de742b31/original/PDS_20SDR.pdf",
            }
        ]
    },
}
JSON_LD = {
    "@context": "https://schema.org",
    "@type": "Product",
    "name": "Smoke Alarm",
    "identifier": "20SDR",
    "brand": {"@type": "Brand", "name": "Kidde"},
    "category": "Smoke Alarm",
    "description": "Cutting edge technology sends fast alerts and enhanced sensing reduces false alarms.",
    "image": ["http://a.mktgcdn.com/p/example/3000x3000.jpg"],
}


def product_html(document: dict = DOCUMENT) -> str:
    payload = quote(json.dumps({"document": document}), safe="")
    return f"""
    <html><head><script type="application/ld+json">{json.dumps(JSON_LD)}</script></head>
    <body><nav><a href="/products">Products</a><a href="/products/smoke-alarms">Smoke Alarm</a></nav>
    <script>pageProps: JSON.parse(decodeURIComponent("{payload}"))</script></body></html>
    """


class FixedDiscovery(ProductUrlDiscoveryStrategy):
    name = "fixed"

    def discover(self, max_products: int | None = None) -> list[str]:
        return [PRODUCT_URL]


class KiddeCollectorTests(unittest.TestCase):
    def test_url_validation_normalizes_and_rejects_non_product_paths(self) -> None:
        self.assertEqual(
            normalize_kidde_product_url(
                "http://kidde.com/products/smoke-alarms/smoke-alarm-aa-battery-powered?ref=test"
            ),
            PRODUCT_URL,
        )
        self.assertEqual(
            normalize_kidde_product_url(
                "https://www.kidde.com/products/new-public-category/example-product"
            ),
            "https://www.kidde.com/products/new-public-category/example-product",
        )
        for value in (
            "https://example.com/products/smoke-alarms/example",
            "https://www.kidde.com/products/smoke-alarms",
            "https://evil.kidde.com/products/smoke-alarms/example",
            "https://www.kidde.com/support/faqs/example",
        ):
            with self.subTest(value=value), self.assertRaises(ValueError):
                normalize_kidde_product_url(value)

    def test_product_page_parsing_uses_structured_manufacturer_facts(self) -> None:
        product = parse_kidde_product_page(product_html(), PRODUCT_URL)
        self.assertEqual(product.brand_name, "Kidde")
        self.assertEqual(product.source_name, "Kidde.com")
        self.assertEqual(product.model_number, "20SDR")
        self.assertEqual(product.manufacturer_sku, "20SDR")
        self.assertEqual(product.category_text, "Smoke Alarm")
        self.assertEqual(product.product_family_name, "Iris / Detect")
        self.assertEqual(product.product_family_confidence, Decimal("1.0"))
        self.assertEqual(product.availability_status, AvailabilityStatus.UNKNOWN)
        self.assertEqual(product.lifecycle_status, ProductLifecycleStatus.CURRENT)
        self.assertEqual(product.specifications[0].name, "Audio Alarm")
        self.assertEqual(normalize_specification_name(product.specifications[0].name), "audio_alarm")
        self.assertTrue(str(product.image_url).startswith("https://"))
        self.assertEqual(product.raw_metadata["support_links"][0]["label"], "Product Data Sheet")
        self.assertEqual(product.raw_metadata["manufacturer_product_line"], "DETECT")

    def test_kidde_category_normalization_does_not_require_manual_review(self) -> None:
        normalized = normalize_product(parse_kidde_product_page(product_html(), PRODUCT_URL))
        self.assertEqual(normalized.category_name, "Smoke Alarm")
        self.assertEqual(normalized.normalized_model_number, "20SDR")
        self.assertFalse(normalized.requires_manual_review)

    def test_family_mapping_requires_explicit_known_product_line(self) -> None:
        self.assertEqual(map_kidde_family({})[:2], (None, None))
        self.assertEqual(map_kidde_family({"c_productLine": "DETECT"})[0], "Iris / Detect")
        self.assertEqual(map_kidde_family({"c_productLine": "Tulip"})[0], "Tulip")
        self.assertIsNotNone(map_kidde_family({"c_productLine": "Unreviewed Line"})[3])
        self.assertIsNotNone(map_kidde_family({"c_productLine": ["DETECT", "Theo"]})[3])

    def test_category_and_sitemap_discovery_extract_only_product_urls(self) -> None:
        category = KiddeCategoryPageDiscovery(
            lambda _: f'<a href="{PRODUCT_URL}">Learn More</a><a href="/products/smoke-alarms">Index</a>',
            category_urls=("https://www.kidde.com/products/smoke-alarms",),
        )
        sitemap = KiddeSitemapDiscovery(
            lambda _: (
                f"<urlset><url><loc>{PRODUCT_URL}</loc></url>"
                "<url><loc>https://www.kidde.com/products</loc></url></urlset>"
            )
        )
        self.assertEqual(category.discover(), [PRODUCT_URL])
        self.assertEqual(sitemap.discover(), [PRODUCT_URL])

    def test_discovery_falls_back_after_safe_category_failure(self) -> None:
        category = KiddeCategoryPageDiscovery(
            lambda _: (_ for _ in ()).throw(CollectionAccessError("HTTP 403; stopping")),
            category_urls=("https://www.kidde.com/products/smoke-alarms",),
        )
        sitemap = KiddeSitemapDiscovery(lambda _: f"<loc>{PRODUCT_URL}</loc>")
        self.assertEqual(FallbackProductUrlDiscovery((category, sitemap)).discover(), [PRODUCT_URL])

    def test_http_403_and_challenge_stop_without_playwright(self) -> None:
        for response in (FakeResponse(403, "forbidden"), FakeResponse(200, "verify you are human")):
            settings = _settings()
            collector = KiddeProductCollector(
                settings, discovery=FixedDiscovery(), session=FakeSession(response)
            )
            with self.subTest(status=response.status_code), self.assertRaises(CollectionAccessError):
                list(collector.collect(max_products=1))

    def test_default_cli_dry_run_does_not_construct_ingestion_service(self) -> None:
        product = parse_kidde_product_page(product_html(), PRODUCT_URL)
        fake_collector = SimpleNamespace(collect=lambda max_products=None: iter([product]))
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "kidde.json"
            with (
                patch("scripts.collect_kidde_products.Settings.from_env", return_value=_settings()),
                patch("scripts.collect_kidde_products.KiddeProductCollector", return_value=fake_collector),
                patch("scripts.collect_kidde_products.ProductIngestionService") as service,
            ):
                exit_code = main(["--max-products", "1", "--output", str(output)])
            self.assertEqual(exit_code, 0)
            service.assert_not_called()
            rendered = json.loads(output.read_text())
            self.assertEqual(rendered[0]["source_name"], "Kidde.com")

    def test_cli_write_flag_requires_environment_gate(self) -> None:
        with (
            patch("scripts.collect_kidde_products.Settings.from_env", return_value=_settings()),
            patch("scripts.collect_kidde_products.KiddeProductCollector") as collector,
            patch("scripts.collect_kidde_products.ProductIngestionService") as service,
        ):
            exit_code = main(["--write-db"])
        self.assertEqual(exit_code, 3)
        collector.assert_not_called()
        service.assert_not_called()


class FakeResponse:
    def __init__(self, status_code: int, text: str) -> None:
        self.status_code = status_code
        self.text = text

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")


class FakeSession:
    def __init__(self, response: FakeResponse) -> None:
        self.response = response
        self.headers: dict[str, str] = {}

    def get(self, url: str, timeout: float) -> FakeResponse:
        return self.response


def _settings() -> SimpleNamespace:
    return SimpleNamespace(
        allow_azure_sql_writes=False,
        kidde_user_agent="test-agent",
        kidde_request_timeout_seconds=1,
        kidde_request_delay_seconds=1,
        kidde_use_playwright=False,
    )


if __name__ == "__main__":
    unittest.main()
