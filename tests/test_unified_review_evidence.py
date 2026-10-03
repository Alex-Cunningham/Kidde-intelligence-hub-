import csv,json,tempfile,unittest,sqlite3
from pathlib import Path
from src.processing.bazaarvoice_staging.unified_review_evidence import integrate_rows,cross_source_audit,normalized_body,upc_tokens,verify_bundle
from src.processing.bazaarvoice_staging.stage import sha256
class UnifiedEvidenceTests(unittest.TestCase):
 def native(self,key='n1',rid='1',body='Real source text'):
  return {'review_key':key,'external_review_id':rid,'review_title':'Title','review_text':body,'rating':'5','review_submitted_at':'','model_id':'','generation':''}
 def network(self,key='w1',rid='2',destination='retailer',body='Network source text'):
  return {'review_key':key,'external_review_id':rid,'review_title':'Title','review_text':body,'rating':'5','destination_instance':destination}
 def test_id_and_content_signal_never_auto_merges_or_populates_bridge(self):
  n=self.native();w=self.network(rid='1',body='Real source text');audit,pairs,groups=cross_source_audit([n],[w]);canonical,destination=integrate_rows([n],[w])
  self.assertEqual(audit['cross_exact_review_id_keys'],1);self.assertEqual(audit['cross_exact_title_body_rating_keys'],1);self.assertEqual(len(pairs),3)
  self.assertIsNone(audit['canonical_customer_review_count']);self.assertIsNone(destination[0]['canonical_review_key']);self.assertFalse(destination[0]['is_canonical_review_count_eligible']);self.assertEqual(len(canonical),1)
 def test_repeated_network_body_does_not_collapse_destinations(self):
  w=[self.network(),self.network(key='w2',destination='other')];audit,pairs,groups=cross_source_audit([self.native()],w);_,destination=integrate_rows([self.native()],w)
  self.assertEqual(audit['network_distinct_source_review_ids'],1);self.assertEqual(audit['network_destination_observations'],2);self.assertEqual(groups[0]['observation_count'],2);self.assertEqual(len(destination),2)
 def test_blank_content_excluded_from_identity_signals(self):
  audit,pairs,groups=cross_source_audit([self.native(body='')],[self.network(body='')]);self.assertEqual(audit['cross_normalized_body_rating_keys'],0);self.assertEqual(pairs,[])
 def test_native_submission_or_model_and_duplicate_grains_fail_closed(self):
  for field,value in [('review_submitted_at','2026-01-01'),('review_date','2026-01-01'),('review_published_at','2026-01-01'),('model_id','10'),('generation','new')]:
   n=self.native();n[field]=value
   with self.assertRaises(ValueError):integrate_rows([n],[self.network()])
  with self.assertRaises(ValueError):integrate_rows([self.native(),self.native()],[self.network()])
  with self.assertRaises(ValueError):integrate_rows([self.native(),self.native(key='another')],[self.network()])
  with self.assertRaises(ValueError):integrate_rows([self.native()],[self.network(),self.network(key='another')])
 def test_normalization_and_upc_tokens_are_evidence_not_identity(self):
  self.assertEqual(normalized_body(' Great\nPRODUCT &amp; easy '),'great product & easy')
  self.assertEqual(upc_tokens('012345678901, 0012345678901'),{'012345678901','0012345678901'})
  # Leading zeros and different-length source tokens are retained, never equated.
  self.assertEqual(len(upc_tokens('012345678901 0012345678901')),2)
 def test_input_bundle_hash_tamper_rejected(self):
  with tempfile.TemporaryDirectory() as temp:
   root=Path(temp);p=root/'fact.csv';p.write_text('key\nx\n');(root/'manifest.json').write_text(json.dumps({'files_sha256':{'fact.csv':sha256(p)}}));verify_bundle(root);p.write_text('tamper')
   with self.assertRaises(ValueError):verify_bundle(root)
if __name__=='__main__':unittest.main()
