from __future__ import annotations

import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from scripts.audit_kidde_catalog import main
from src.auditing.kidde_catalog import (
    build_audit_report,
    build_manifest,
    diff_manifests,
    load_manifest,
    write_json_atomic,
)
from src.collectors.kidde_discovery import (
    KiddeDiscoveredUrl,
    KiddeDiscoverySource,
    KiddeUnifiedCatalogDiscovery,
    KiddeUnifiedDiscoveryResult,
)


SMOKE_URL = "https://www.kidde.com/products/smoke-alarms/example-smoke-alarm"
CO_URL = "https://www.kidde.com/products/carbon-monoxide-alarms/example-co-alarm"
COMBO_URL = "https://www.kidde.com/products/combo-alarms/example-combo-alarm"
NOW = "2026-08-17T12:00:00Z"


def product_html(model: str = "MODEL-1", title: str = "Example Smoke Alarm") -> str:
    payload = {
        "@context": "https://schema.org",
        "@type": "Product",
        "name": title,
        "identifier": model,
        "sku": model,
        "brand": {"@type": "Brand", "name": "Kidde"},
        "category": "Smoke Alarm",
    }
    return (
        '<html><head><script type="application/ld+json">'
        + json.dumps(payload)
        + "</script></head><body></body></html>"
    )


def discovery_result(*urls: str) -> KiddeUnifiedDiscoveryResult:
    result = KiddeUnifiedDiscoveryResult()
    for url in urls:
        result.add(
            url,
            KiddeDiscoverySource("kidde_sitemap", "https://www.kidde.com/sitemap.xml", NOW),
        )
    return result


class KiddeCatalogAuditTests(unittest.TestCase):
    def test_catalog_index_adds_new_category_to_traversal(self) -> None:
        index = "https://www.kidde.com/products"
        category = "https://www.kidde.com/products/new-public-category"
        documents = {
            index: '<a href="/products/new-public-category">New category</a>',
            category: f'<a href="{SMOKE_URL}">Product</a>',
        }
        result = KiddeUnifiedCatalogDiscovery(
            fetch=documents.__getitem__,
            index_urls=(index,),
            category_urls=(),
            sitemap_urls=(),
        ).discover()
        self.assertEqual(list(result.urls), [SMOKE_URL])
        self.assertEqual(result.pages_visited, [index, category])

    def test_unified_discovery_unions_sources_and_preserves_provenance(self) -> None:
        category = "https://www.kidde.com/products/smoke-alarms"
        sitemap = "https://www.kidde.com/sitemap.xml"
        documents = {
            category: f'<a href="{SMOKE_URL}">Smoke</a>',
            sitemap: f"<urlset><url><loc>{SMOKE_URL}</loc></url><url><loc>{CO_URL}</loc></url></urlset>",
        }
        with tempfile.TemporaryDirectory() as directory:
            reviewed = Path(directory) / "reviewed.txt"
            reviewed.write_text(f"{SMOKE_URL}?campaign=x\n{COMBO_URL}\n", encoding="utf-8")
            result = KiddeUnifiedCatalogDiscovery(
                fetch=documents.__getitem__,
                index_urls=(),
                category_urls=(category,),
                sitemap_urls=(sitemap,),
                reviewed_url_file=reviewed,
                clock=lambda: datetime(2026, 8, 17, 12, tzinfo=timezone.utc),
            ).discover()

        self.assertEqual(set(result.urls), {SMOKE_URL, CO_URL, COMBO_URL})
        self.assertEqual(
            {source.strategy for source in result.urls[SMOKE_URL].sources},
            {"reviewed_url_file", "kidde_category_pages", "kidde_sitemap"},
        )
        self.assertGreaterEqual(result.duplicate_normalized_urls_suppressed, 2)

    def test_pagination_traverses_next_links_and_honors_page_boundary(self) -> None:
        root = "https://www.kidde.com/products/smoke-alarms"
        page_two = root + "?page=2"
        page_three = root + "?page=3"
        calls: list[str] = []
        documents = {
            root: f'<a href="{SMOKE_URL}">One</a><a rel="next" href="?page=2">Next</a>',
            page_two: f'<a href="{CO_URL}">Two</a><a aria-label="Next" href="?page=3">Next</a>',
            page_three: f'<a href="{COMBO_URL}">Three</a>',
        }

        def fetch(url: str) -> str:
            calls.append(url)
            return documents[url]

        result = KiddeUnifiedCatalogDiscovery(
            fetch=fetch,
            index_urls=(),
            category_urls=(root,),
            sitemap_urls=(),
            max_pages_per_category=2,
        ).discover()
        self.assertEqual(calls, [root, page_two])
        self.assertEqual(set(result.urls), {SMOKE_URL, CO_URL})
        self.assertEqual(result.pagination_pages_visited, [page_two])
        self.assertEqual(result.pagination_links_discovered, [page_two, page_three])
        self.assertTrue(any("max page limit 2" in issue.reason for issue in result.issues))

    def test_manifest_persistence_and_not_observed_handling(self) -> None:
        first = build_manifest(discovery_result(SMOKE_URL), lambda _: product_html(), observed_at=NOW)
        second_time = "2026-08-18T12:00:00Z"
        second = build_manifest(
            KiddeUnifiedDiscoveryResult(),
            lambda _: self.fail("not-observed products must not be fetched"),
            previous_manifest=first,
            observed_at=second_time,
        )
        item = second["products"][0]
        self.assertEqual(item["observation_status"], "not_observed")
        self.assertEqual(item["last_seen"], NOW)
        self.assertEqual(item["lifecycle"], "unknown")

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "manifest.json"
            write_json_atomic(path, second)
            self.assertEqual(load_manifest(path), second)

    def test_manifest_diff_reports_new_missing_changed_and_parse_transitions(self) -> None:
        previous = {
            "products": [
                {
                    "url": SMOKE_URL,
                    "parse_status": "failed",
                    "product_title": None,
                    "model_number": None,
                },
                {"url": CO_URL, "parse_status": "success", "product_title": "Old"},
            ]
        }
        current = {
            "products": [
                {
                    "url": SMOKE_URL,
                    "observation_status": "observed",
                    "parse_status": "success",
                    "product_title": "Recovered",
                    "model_number": "M1",
                },
                {
                    "url": COMBO_URL,
                    "observation_status": "observed",
                    "parse_status": "failed",
                },
                {"url": CO_URL, "observation_status": "not_observed", "parse_status": "success"},
            ]
        }
        diff = diff_manifests(previous, current)
        self.assertEqual(diff["newly_discovered_urls"], [COMBO_URL])
        self.assertEqual(diff["not_observed_urls"], [CO_URL])
        self.assertEqual(diff["previous_parse_failures_now_successful"], [SMOKE_URL])
        self.assertTrue(diff["changed_product_fields"])

    def test_parse_accounting_duplicate_identifiers_and_zero_category_warning(self) -> None:
        result = discovery_result(SMOKE_URL, CO_URL, COMBO_URL)

        def fetch(url: str) -> str:
            if url == COMBO_URL:
                return "<html>not a product</html>"
            return product_html(model="SHARED")

        manifest = build_manifest(result, fetch, observed_at=NOW)
        report = build_audit_report(
            result,
            manifest,
            category_urls=(
                "https://www.kidde.com/products/smoke-alarms",
                "https://www.kidde.com/products/smart",
            ),
        )
        self.assertEqual(report["parsing"]["successful_parses"], 2)
        self.assertEqual(report["parsing"]["failed_parses"], 1)
        self.assertEqual(report["parsing"]["model_duplicates"][0]["identifier"], "SHARED")
        self.assertEqual(
            {warning["category"] for warning in report["discovery"]["category_warnings"]},
            {"Smoke Alarms", "Smart"},
        )

    def test_manual_review_parse_is_counted_separately_from_failure(self) -> None:
        payload = {
            "@context": "https://schema.org",
            "@type": "Product",
            "name": "Unclassified Safety Widget",
            "identifier": "WIDGET-1",
            "brand": {"@type": "Brand", "name": "Kidde"},
            "category": "Unclassified",
        }
        html = (
            '<script type="application/ld+json">' + json.dumps(payload) + "</script>"
        )
        result = discovery_result(SMOKE_URL)
        manifest = build_manifest(result, lambda _: html, observed_at=NOW)
        report = build_audit_report(result, manifest, category_urls=())
        self.assertEqual(report["parsing"]["successful_parses"], 1)
        self.assertEqual(report["parsing"]["manual_review_parses"], 1)
        self.assertEqual(report["parsing"]["failed_parses"], 0)

    def test_access_restriction_stops_subsequent_parse_requests(self) -> None:
        result = discovery_result(SMOKE_URL, CO_URL)
        calls: list[str] = []

        def blocked(url: str) -> str:
            calls.append(url)
            raise RuntimeError("Kidde.com returned HTTP 403; stopping")

        manifest = build_manifest(result, blocked, observed_at=NOW)
        self.assertEqual(len(calls), 1)
        statuses = [item["parse_status"] for item in manifest["products"]]
        self.assertEqual(statuses.count("failed"), 1)
        self.assertEqual(statuses.count("not_attempted"), 1)

    def test_audit_cli_never_constructs_an_azure_connection(self) -> None:
        result = discovery_result(SMOKE_URL)
        fake_collector = SimpleNamespace(_fetch=lambda _: product_html())
        fake_discovery = SimpleNamespace(discover=lambda max_products=None: result)
        with tempfile.TemporaryDirectory() as directory:
            manifest = Path(directory) / "manifest.json"
            report = Path(directory) / "report.json"
            with (
                patch("scripts.audit_kidde_catalog.Settings.from_env", return_value=SimpleNamespace()),
                patch("scripts.audit_kidde_catalog.KiddeProductCollector", return_value=fake_collector),
                patch(
                    "scripts.audit_kidde_catalog.KiddeUnifiedCatalogDiscovery",
                    return_value=fake_discovery,
                ),
                patch("src.database.connection.AzureSqlConnectionFactory.connect") as connect,
            ):
                exit_code = main(
                    ["--manifest", str(manifest), "--output", str(report)]
                )
        self.assertEqual(exit_code, 0)
        connect.assert_not_called()


if __name__ == "__main__":
    unittest.main()
