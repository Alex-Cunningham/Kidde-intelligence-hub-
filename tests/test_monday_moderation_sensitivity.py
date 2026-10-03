import json
import sys
import unittest
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
import build_monday_intelligence as base
import build_monday_moderation_sensitivity as sensitivity

class ModerationSensitivityTests(unittest.TestCase):
 @classmethod
 def setUpClass(cls):
  cls.rows,_,_=base.load()
  cls.baseline=json.loads(sensitivity.BASELINE.read_text())
  cls.output=sensitivity.build(cls.rows,cls.baseline)
 def test_pinned_source_and_population_partition(self):
  self.assertEqual(sensitivity.sha(sensitivity.BASELINE),sensitivity.BASELINE_SHA)
  self.assertEqual(self.output['overall']['all_statuses']['n'],4450)
  self.assertEqual(self.output['overall']['approved_only']['n'],4270)
  self.assertEqual(self.output['overall']['excluded_nonapproved']['n'],180)
  self.assertEqual(self.output['overall']['excluded_status_counts'],{'Rejected':179,'Pending':1})
  self.assertEqual(self.output['overall']['approved_only']['rating_sum']+self.output['overall']['excluded_nonapproved']['rating_sum'],12100)
 def test_period_and_concept_reconciliation(self):
  for status in ['all_statuses','approved_only','excluded_nonapproved']:
   self.assertEqual(sum(self.output['periods'][p][status]['n'] for p in sensitivity.PERIODS),self.output['overall'][status]['n'])
  self.assertEqual(len(self.output['requested_concepts']),13)
  self.assertEqual(len(self.output['theme_groups']),10)
  for concept in self.output['requested_concepts']:
   for status in ['all_statuses','approved_only']:
    self.assertEqual(sum(concept[p][status]['term_match_n'] for p in sensitivity.PERIODS),concept['overall'][status]['term_match_n'])
 def test_gap_and_monthly_reconciliation(self):
  self.assertEqual(self.output['period_comparison']['later_minus_earlier_average_all_statuses'],-0.5577)
  self.assertEqual(self.output['period_comparison']['later_minus_earlier_average_approved_only'],-0.5519)
  for status in ['all_statuses','approved_only']:
   self.assertEqual(sum(m[status]['n'] for m in self.output['monthly']),self.output['overall'][status]['n'])
   self.assertEqual(sum(m[status]['rating_sum'] for m in self.output['monthly']),self.output['overall'][status]['rating_sum'])
 def test_aggregate_privacy(self):
  public=json.dumps(self.output)
  self.assertNotIn('external_review_id',public)
  self.assertNotIn('review_text',public)
  self.assertNotIn('review_title',public)
if __name__=='__main__':unittest.main()
