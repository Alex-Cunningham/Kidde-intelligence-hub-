import json
import sys
import unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
import build_monday_intelligence as base
import build_monday_insight_candidates as insights

class InsightCandidatesTests(unittest.TestCase):
 @classmethod
 def setUpClass(cls):
  cls.rows,_,_=base.load()
  args=[json.loads(p.read_text()) for p in (insights.BASE,insights.SENS,insights.REC,insights.VAL)]
  cls.status,cls.cards=insights.build(cls.rows,*args)
 def test_all_13_are_mentions_not_validated_counts(self):
  self.assertEqual(len(self.status['concepts']),13)
  self.assertTrue(all(c['validated_theme_n'] is None for c in self.status['concepts']))
  f=next(c for c in self.status['concepts'] if c['concept']=='false alarms')
  self.assertEqual((f['mention_match_n'],f['mention_rating_sum']),(829,1086))
  self.assertEqual(f['bounded_audit']['provisional_true_positive_n'],106)
  self.assertIsNone(f['bounded_audit']['validated_population_n'])
 def test_card_requirements_and_privacy(self):
  cards=self.cards['candidate_insights']
  self.assertEqual(len(cards),4)
  for c in cards:
   self.assertTrue(all(c[k] for k in ('what_it_is','why_it_matters','evidence','sample_size','limitations','possible_action','interpretation')))
  public=json.dumps([self.status,self.cards])
  self.assertNotIn('external_review_id',public)
  self.assertNotIn('review_text',public)
 def test_pinned_inputs(self):
  for name,p in [('base',insights.BASE),('sensitivity',insights.SENS),('rating_reconciliation',insights.REC),('false_alarm_sample',insights.VAL)]:self.assertEqual(insights.sha(p),insights.EXPECTED[name])
if __name__=='__main__':unittest.main()
