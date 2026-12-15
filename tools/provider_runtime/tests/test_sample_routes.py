import sys
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sample_routes import audit, capture
from unittest.mock import patch


class SampleRouteTests(unittest.TestCase):
    def test_paid_target_probe_is_paused_before_credentials(self):
        from control import ControlError
        with patch('sample_routes.load_credential') as credential:
            with self.assertRaisesRegex(ControlError, 'PAID_COLLECTION_PAUSED_BY_USER'):
                capture('scavio_target', '95193662', 'test', 'unused', None)
            credential.assert_not_called()

    def test_paused_amazon_cannot_load_credentials_or_spend(self):
        with patch('sample_routes.load_credential') as credential:
            with self.assertRaisesRegex(ValueError, 'AMAZON_PAUSED_BY_USER'):
                capture('apish_amazon', 'B0CY3BZCX9', 'test', 'unused', None)
            credential.assert_not_called()
    def test_foreign_marketplace_is_visible_never_promoted(self):
        r = audit({"asin":"B0CY3BZCX9", "reviews_from":"amazon.ca", "reviews":[{"id":"R1"}]},
                  "apish_amazon", "B0CY3BZCX9")
        self.assertEqual(r["accepted_observations"], 0)
        self.assertFalse(r["full_delta_available"])
        self.assertEqual(r["marketplace"], "amazon.ca")
    def test_target_aggregates_cannot_become_individual_observations(self):
        r = audit({"data":{"tcin":"95193662","rating_count":100,"reviews":[]}},
                  "scavio_target", "95193662")
        self.assertEqual(r["raw_rows"], 0)
        self.assertEqual(r["accepted_observations"], 0)
    def test_product_identity_mismatch_stops(self):
        with self.assertRaisesRegex(ValueError, "IDENTITY_CONFLICT"):
            audit({"data":{"tcin":"wrong","reviews":[]}}, "scavio_target", "95193662")
    def test_schema_loss_stops(self):
        with self.assertRaisesRegex(ValueError, "SCHEMA_DRIFT"):
            audit({"asin":"B0CY3BZCX9"}, "apish_amazon", "B0CY3BZCX9")
