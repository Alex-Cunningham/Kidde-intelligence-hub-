import json
import sys
import unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
import build_monday_intelligence as base
import build_monday_rating_reconciliation as rec

class RatingReconciliationTests(unittest.TestCase):
 @classmethod
 def setUpClass(cls):
  cls.rows,_,_=base.load();cls.result=rec.build(cls.rows)
 def test_cross_axis_status_and_period_boundaries(self):
  c=self.result['rating_cells']
  self.assertEqual(c['all_statuses']['all_ui_posted_dates']['n'],4450)
  self.assertEqual(c['approved_only']['all_ui_posted_dates']['n'],4270)
  self.assertEqual(c['rejected_only']['all_ui_posted_dates']['n'],179)
  self.assertEqual(c['pending_only']['all_ui_posted_dates']['n'],1)
  for s in c:
   self.assertEqual(c[s][rec.EARLY]['n']+c[s][rec.LATER]['n'],c[s]['all_ui_posted_dates']['n'])
   self.assertEqual(c[s][rec.EARLY]['rating_sum']+c[s][rec.LATER]['rating_sum'],c[s]['all_ui_posted_dates']['rating_sum'])
  self.assertEqual(c['all_statuses'][rec.EARLY]['n'],1355)
  self.assertEqual(c['all_statuses'][rec.LATER]['n'],3095)
 def test_product_mix_cells_reconcile(self):
  for s in ['all_statuses','approved_only']:
   m=self.result['product_mix'][s];c=self.result['rating_cells'][s]
   self.assertEqual(m['earlier_only']['earlier']['n']+m['common_support']['earlier']['n'],c[rec.EARLY]['n'])
   self.assertEqual(m['later_only']['later']['n']+m['common_support']['later']['n'],c[rec.LATER]['n'])
   self.assertEqual(m['common_support']['source_product_ids']+m['earlier_only']['source_product_ids']+m['later_only']['source_product_ids'],m['all_source_product_ids'])
  self.assertEqual(self.result['product_mix']['all_statuses']['common_support']['source_product_ids'],83)
  self.assertEqual(self.result['product_mix']['all_statuses']['stable_20_each_period']['source_product_ids'],14)
 def test_pinned_inputs_and_privacy(self):
  self.assertEqual(rec.sha(rec.BASE),rec.BASE_SHA)
  self.assertEqual(rec.sha(rec.SENS),rec.SENS_SHA)
  public=json.dumps(self.result)
  self.assertNotIn('external_review_id',public)
  self.assertNotIn('review_text',public)
if __name__=='__main__':unittest.main()
