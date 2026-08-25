from __future__ import annotations

import unittest
from decimal import Decimal

from src.models.products import CollectedProduct, ProductSpecification
from src.processing.normalization import (
    canonicalize_lowes_url,
    classify_category,
    normalize_identifier,
    normalize_product,
)


class NormalizationTests(unittest.TestCase):
    def test_normalizes_model_url_category_and_duplicate_specs(self) -> None:
        product = CollectedProduct(
            brand_name=" first alert ",
            title="Hardwired Smoke & Carbon Monoxide Alarm",
            url="http://lowes.com/pd/example/12345?store=1",
            model_number=" smco-100v / ac ",
            specifications=[
                ProductSpecification(name="Battery Type", value="AA"),
                ProductSpecification(name="battery-type", value="Should not replace first"),
            ],
        )

        normalized = normalize_product(product)

        self.assertEqual(normalized.category_name, "Smoke + Carbon Monoxide Combo Alarm")
        self.assertEqual(normalized.normalized_model_number, "SMCO-100V-AC")
        self.assertEqual(normalized.canonical_product_name, product.title)
        self.assertEqual(normalized.canonical_url, "https://www.lowes.com/pd/example/12345")
        self.assertEqual(len(normalized.specifications), 1)
        self.assertFalse(normalized.requires_manual_review)

    def test_uncertain_identifier_and_category_routes_to_review(self) -> None:
        product = CollectedProduct(
            brand_name="First Alert",
            title="Home Safety Device",
            url="https://www.lowes.com/pd/example/999",
        )
        normalized = normalize_product(product)
        self.assertTrue(normalized.requires_manual_review)
        self.assertEqual(normalized.category_name, "Other Safety Product")
        self.assertIn("category", normalized.review_reason or "")
        self.assertIn("identifier", normalized.review_reason or "")

    def test_identifier_and_url_normalization(self) -> None:
        self.assertEqual(normalize_identifier(" 1043691 / CO615 "), "1043691-CO615")
        self.assertEqual(
            canonicalize_lowes_url("https://lowes.com/pd/name/100/?cm_mmc=x#reviews"),
            "https://www.lowes.com/pd/name/100",
        )

    def test_kidde_combo_models_with_plus_co_are_not_classified_as_co_only(self) -> None:
        for title in (
            "Combo Smoke + CO Alarm, 10-Year Battery Powered",
            "Combo Smoke + CO Alarm, Hardwired with 10-Year Backup Battery and Voice Alerts",
        ):
            category, confidence = classify_category(title, "Combo Alarms")
            self.assertEqual(category, "Smoke + Carbon Monoxide Combo Alarm")
            self.assertEqual(confidence, Decimal("0.98"))


if __name__ == "__main__":
    unittest.main()
