from __future__ import annotations

import unittest
from decimal import Decimal

from src.collectors.lowes import parse_lowes_product_page
from src.models.products import AvailabilityStatus


HTML = """
<html><head><script type="application/ld+json">
{
  "@context": "https://schema.org", "@type": "Product",
  "name": "First Alert Battery-operated Carbon Monoxide Detector",
  "brand": {"@type": "Brand", "name": "First Alert"},
  "sku": "986244", "mpn": "1039752-CO710-6", "gtin12": "029054018151",
  "image": ["https://mobileimages.lowes.com/productimages/example.jpeg"],
  "description": "A ten-year carbon monoxide alarm.",
  "category": "Carbon Monoxide Detectors",
  "offers": {"@type": "Offer", "price": "52.98", "priceCurrency": "USD", "availability": "https://schema.org/InStock"},
  "aggregateRating": {"@type": "AggregateRating", "ratingValue": "4.7", "reviewCount": "239", "bestRating": "5"}
}
</script></head><body>
<div>Item #986244 | Model #1039752-CO710-6</div>
<table><tr><th>Battery Type</th><td>Lithium</td></tr></table>
</body></html>
"""


class LowesParserTests(unittest.TestCase):
    def test_extracts_structured_product_facts(self) -> None:
        product = parse_lowes_product_page(HTML, "https://www.lowes.com/pd/example/1000456461")
        self.assertEqual(product.brand_name, "First Alert")
        self.assertEqual(product.source_product_id, "986244")
        self.assertEqual(product.model_number, "1039752-CO710-6")
        self.assertEqual(product.price, Decimal("52.98"))
        self.assertEqual(product.rating, Decimal("4.7"))
        self.assertEqual(product.review_count, 239)
        self.assertEqual(product.availability_status, AvailabilityStatus.IN_STOCK)
        self.assertEqual(product.specifications[0].name, "Battery Type")


if __name__ == "__main__":
    unittest.main()
