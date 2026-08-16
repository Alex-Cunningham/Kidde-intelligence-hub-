from __future__ import annotations

import unittest
from decimal import Decimal

from src.processing.deduplication import price_observation_changed, rating_observation_changed


class ObservationDeduplicationTests(unittest.TestCase):
    def test_unchanged_price_is_not_appended(self) -> None:
        latest = (Decimal("42.9800"), Decimal("49.9800"), "USD")
        self.assertFalse(
            price_observation_changed(latest, Decimal("42.9800"), Decimal("49.9800"), "USD")
        )
        self.assertTrue(
            price_observation_changed(latest, Decimal("39.9800"), Decimal("49.9800"), "USD")
        )

    def test_unchanged_rating_is_not_appended(self) -> None:
        latest = (Decimal("4.70"), Decimal("5.00"), 239)
        self.assertFalse(rating_observation_changed(latest, Decimal("4.70"), Decimal("5.00"), 239))
        self.assertTrue(rating_observation_changed(latest, Decimal("4.70"), Decimal("5.00"), 240))
        self.assertFalse(rating_observation_changed(None, None, Decimal("5.00"), None))


if __name__ == "__main__":
    unittest.main()
