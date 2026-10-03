import importlib.util
import json
import unittest
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('monday_intelligence',ROOT/'scripts/build_monday_intelligence.py')
m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)

class MondayIntelligenceTests(unittest.TestCase):
 @classmethod
 def setUpClass(cls):
  cls.rows,_,cls.source_hash=m.load()
  cls.result,cls.evidence=m.build(cls.rows,cls.source_hash)
 def test_reconciles_known_cohort_and_periods(self):
  self.assertEqual(self.result['overall']['n'],4450)
  self.assertEqual(self.result['overall']['rating_sum'],12100)
  self.assertEqual(sum(x['n'] for x in self.result['monthly']),4450)
  self.assertEqual(sum(x['rating_sum'] for x in self.result['monthly']),12100)
  self.assertEqual(len(self.result['monthly']),33)
  self.assertEqual(self.result['periods']['jan_aug_2024']['n'],1355)
  self.assertEqual(self.result['periods']['sep_2024_present']['n'],3095)
 def test_product_grain_and_threshold(self):
  products=self.result['products']
  self.assertEqual(sum(x['all']['n'] for x in products),4450)
  self.assertEqual(len({x['source_product_id'] for x in products}),len(products))
  self.assertTrue(all(x['pre']['n']+x['post']['n']==x['all']['n'] for x in products))
  self.assertTrue(all((x['pre']['n']>=20 and x['post']['n']>=20)==x['comparison_eligible'] for x in products))
 def test_theme_evidence_is_multi_label_but_private(self):
  self.assertEqual(sum(x['term_match_review_n'] for x in self.result['themes']),len(self.evidence))
  self.assertGreater(len(self.evidence),4450)
  public=json.dumps(self.result)
  self.assertNotIn('review_text',public)
  self.assertNotIn('external_review_id',public)
  self.assertTrue(all(x['measurement']=='unvalidated multi-label lexical candidate' for x in self.result['themes']))
 def test_requested_concepts_and_presenter_lists(self):
  self.assertEqual(len(self.result['requested_concepts']),13)
  self.assertEqual(set(self.result['requested_concept_to_theme_group']),{c['concept'] for c in self.result['requested_concepts']})
  for r in self.rows:
   value=r['review_title']+' '+r['review_text']
   for concept in ('nuisance alarms','false alarms','installation','setup','battery','chirping'):
    if m.CONCEPT_PATTERNS[concept].search(value):
     self.assertIn(m.CONCEPT_TO_GROUP[concept],m.tags(r))
  pc=self.result['presenter_candidates']
  self.assertTrue(all(pc[k] for k in ('top_positive','top_negative','persistent','emerging')))
  self.assertEqual(self.result['fixed_product_mix_diagnostic']['eligible_source_product_ids'],14)
  self.assertTrue(all(c['average_review_rating'] is not None for c in self.result['requested_concepts']))
 def test_source_integrity_guard(self):
  self.assertEqual(self.source_hash,'3b3caee91280ad1a58f1588fe77c63bf897e788fa323ab9fffd0953a4ca606a8')
  self.assertTrue(all(r['review_submitted_at']=='' for r in self.rows))
if __name__=='__main__':unittest.main()
