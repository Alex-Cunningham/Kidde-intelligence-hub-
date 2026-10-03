import json
import sys
import unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
import build_monday_intelligence as base
import validate_monday_false_alarm_sample as validation

class FalseAlarmSampleTests(unittest.TestCase):
 @classmethod
 def setUpClass(cls):
  cls.rows,_,_=base.load()
  cls.sample=validation.read(validation.PRIVATE/'sample_120.csv')
  cls.labels=validation.read(validation.PRIVATE/'labels_120.csv')
 def test_deterministic_source_bound_sample(self):
  result=validation.build(self.rows,self.sample,self.labels)
  self.assertEqual(result['sampling']['frame_n'],829)
  self.assertEqual(result['sampling']['sample_n'],120)
  self.assertEqual(result['annotation']['counts'],{'true_positive':106,'false_positive':10,'ambiguous':4})
  self.assertEqual(sum(result['sample_vs_frame']['frame_star_counts'].values()),829)
 def test_changed_label_identity_rejected(self):
  changed=[dict(x) for x in self.labels]
  changed[0]['external_review_id']='not-the-sampled-id'
  with self.assertRaises(ValueError):validation.build(self.rows,self.sample,changed)
 def test_aggregate_has_no_customer_text_or_ids(self):
  result=validation.build(self.rows,self.sample,self.labels)
  text=json.dumps(result)
  self.assertNotIn('external_review_id',text)
  self.assertNotIn('review_text',text)
  self.assertNotIn('review_title',text)
if __name__=='__main__':unittest.main()
