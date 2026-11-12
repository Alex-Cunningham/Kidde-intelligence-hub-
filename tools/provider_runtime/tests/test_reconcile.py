import copy
import unittest
from reconcile import reconcile


class ReconciliationTests(unittest.TestCase):
    def setUp(self):
        self.source = {"id": "provider-uuid", "legacy_id": "12345", "date": "2026-01-01T01:00:00Z",
                       "rating": 5, "title": None, "text": None,
                       "raw": {"id": "provider-uuid", "legacyId": "12345", "productId": "1000456461"}}
        self.payload = {"id": "1000456461", "reviews": [self.source]}
        self.baseline = [{"ObservationKey": "Lowe's:lowes:12345", "Brand": "First Alert", "Retailer": "Lowe's",
                          "SourceListing": "1000456461", "SourceDate": "2026-01-01", "Rating": 5,
                          "ReviewText": None, "ReviewTitle": None}]

    def run_reconcile(self):
        return reconcile("apish_lowes", self.payload, self.baseline, "1000456461", "First Alert")

    def test_exact_match_does_not_qualify_or_import(self):
        result = self.run_reconcile()
        self.assertEqual({"EXACT_ACCEPTED_MATCH": 1}, result["counts"])
        self.assertFalse(result["source_qualified"])
        self.assertEqual(0, result["accepted_additions"])

    def test_existing_revision_is_held(self):
        self.source["rating"] = 1
        self.assertEqual({"EXISTING_ID_DIFFERENCE_HELD": 1}, self.run_reconcile()["counts"])

    def test_same_text_does_not_create_identity_crosswalk(self):
        self.source.update(legacy_id="99999",raw={"id":"provider-uuid","legacyId":"99999","productId":"1000456461"})
        self.assertEqual({"UNSEEN_ID_PENDING_SOURCE_QUALIFICATION":1},self.run_reconcile()["counts"])

    def test_multiple_namespaces_are_not_merged(self):
        other=copy.deepcopy(self.baseline[0]);other['ObservationKey']='other:12345';self.baseline.append(other)
        self.assertEqual({"AMBIGUOUS_ACCEPTED_NAMESPACE":1}, self.run_reconcile()["counts"])

    def test_different_retailer_does_not_match(self):
        self.baseline[0]['Retailer']='Amazon'
        self.assertEqual({"UNSEEN_ID_PENDING_SOURCE_QUALIFICATION":1},self.run_reconcile()["counts"])

    def test_wrong_listing_aborts(self):
        self.payload['id']='different'
        with self.assertRaisesRegex(ValueError,'LISTING_MISMATCH'):self.run_reconcile()

    def test_crosswalk_conflict_aborts(self):
        self.source['raw']['legacyId']='different'
        with self.assertRaisesRegex(ValueError,'CROSSWALK_CONFLICT'):self.run_reconcile()

    def test_missing_optional_text_stays_null(self):
        before=copy.deepcopy(self.source);self.run_reconcile();self.assertEqual(before,self.source)

    def test_amazon_is_not_enabled(self):
        with self.assertRaisesRegex(ValueError,'ROUTE_NOT_ENABLED'):
            reconcile('apish_amazon',{},[], 'x','First Alert')
