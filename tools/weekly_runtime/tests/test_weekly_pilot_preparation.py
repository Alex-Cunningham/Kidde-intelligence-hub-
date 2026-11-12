import unittest
from datetime import datetime

from scripts.prepare_weekly_pilot import _classify_listings, _select_refresh_targets


def listing(**overrides):
    value = {
        "listing_id": 1, "product_id": 1, "source_product_id": "100",
        "bridge_count": 1, "confirmed_primary_count": 1, "product_sku_id": 1,
        "source_identity_count": 1,
        "is_active_record": True, "product_lifecycle_status": "active",
        "review_count": 5, "latest_collected_at": datetime(2026, 8, 1),
    }
    value.update(overrides)
    return value


class WeeklyPilotPreparationTests(unittest.TestCase):
    def test_only_one_confirmed_primary_live_identity_is_selectable(self) -> None:
        candidates, blocked = _classify_listings([
            listing(),
            listing(listing_id=2, source_product_id=None),
            listing(listing_id=3, source_product_id="300", bridge_count=2),
        ])
        self.assertEqual([row["source_product_id"] for row in candidates], ["100"])
        self.assertEqual([row["reason"] for row in blocked],
                         ["missing_source_product_id", "listing_bridge_count_not_one"])

    def test_weekly_selection_prioritizes_existing_review_refresh(self) -> None:
        rows, blocked = _classify_listings([
            listing(listing_id=1, source_product_id="old", review_count=2,
                    latest_collected_at=datetime(2026, 7, 1)),
            listing(listing_id=2, source_product_id="recent", review_count=3,
                    latest_collected_at=datetime(2026, 8, 31)),
            listing(listing_id=3, source_product_id="new", review_count=0,
                    latest_collected_at=None),
        ])
        self.assertEqual(blocked, [])
        selected = _select_refresh_targets(rows, 2)
        self.assertEqual([row["source_product_id"] for row in selected], ["old", "recent"])


if __name__ == "__main__":
    unittest.main()
