import unittest
from src.processing.bazaarvoice_staging.network_reconciliation import CORE,compare_reports
class NetworkReconciliationTests(unittest.TestCase):
 def row(self):return {k:'value' for k in CORE}|{'Review ID':'123','Network Destination (Destination Instance)':'retailer'}
 def test_optional_response_columns_do_not_create_review_conflict(self):
  a=self.row();b={**a,'Response ID':'optional','Response Submission Date':'2026-09-01'};r=compare_reports([a],[b]);self.assertTrue(r['all_shared_fields_agree']);self.assertEqual(r['compatible_different_column_projections'],1)
 def test_any_shared_value_conflict_blocks_approval(self):
  for field in ('Overall Rating','Review Submission Date','Product ID','Review Text'):
   a=self.row();r=compare_reports([a],[{**a,field:'changed'}]);self.assertFalse(r['all_shared_fields_agree']);self.assertEqual(r['conflicting_shared_field_counts'],{field:1})
 def test_destination_is_part_of_identity(self):
  a=self.row();self.assertEqual(compare_reports([a],[{**a,'Network Destination (Destination Instance)':'other'}])['overlap_identities'],0)
 def test_duplicate_identity_rejected(self):
  with self.assertRaises(ValueError):compare_reports([self.row(),self.row()],[self.row()])
if __name__=='__main__':unittest.main()
