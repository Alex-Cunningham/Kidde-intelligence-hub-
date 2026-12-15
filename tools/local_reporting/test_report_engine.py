import copy,json,sqlite3,tempfile,unittest,os
from pathlib import Path
from report_engine import *

class ReportingTests(unittest.TestCase):
 def setUp(self):
  self.rows=[{'ObservationKey':'a','Brand':'Kidde','Retailer':'Amazon','SourceListing':'x','ProductClass':'CO','Model':None,'SourceDate':'2026-10-01','Month':'2026-10','Rating':5,'ReviewText':'yes','Chirping':1,'Support':0},{'ObservationKey':'b','Brand':'Kidde','Retailer':'Walmart','SourceListing':'y','ProductClass':'CO','Model':None,'SourceDate':'2026-10-31','Month':'2026-10','Rating':1,'ReviewText':'\t\n\u00a0','Chirping':1,'Support':1},{'ObservationKey':'c','Brand':'First Alert','Retailer':'Amazon','SourceListing':'z','ProductClass':'SMOKE','Model':None,'SourceDate':'2026-09-30','Month':'2026-09','Rating':4,'ReviewText':'ok','Chirping':0,'Support':1}]
  self.req={'start':'2026-10-01','end':'2026-10-31'}
 def calc(self,q=None,rows=None): return run_report(self.rows if rows is None else rows,{'release_id':'test','coverage':'Partial'}, {'database_sha256':'test'},self.req if q is None else q)[0]
 def test_inclusive_dates(self): self.assertEqual(self.calc()['overall']['total_ratings'],2)
 def test_rating_only(self): self.assertEqual(self.calc()['overall']['total_reviews'],1)
 def test_weighted_average(self): self.assertEqual(self.calc()['overall']['rating_score'],3)
 def test_top_bottom(self): self.assertEqual(self.calc()['overall']['top_two_box'],.5);self.assertEqual(self.calc()['overall']['bottom_two_box'],.5)
 def test_multi_retailer(self): self.assertEqual(self.calc(dict(self.req,retailers=['Amazon','Walmart']))['overall']['total_ratings'],2)
 def test_exclude_amazon(self): self.assertEqual(self.calc(dict(self.req,retailers=[x for x in APPROVED if x!='Amazon']))['overall']['rating_score'],1)
 def test_empty_population(self): r=self.calc(dict(self.req,retailers=['Target']));self.assertIsNone(r['overall']['rating_score']);self.assertEqual(r['groups'][0]['total_ratings'],0)
 def test_theme_or_no_doublecount(self): self.assertEqual(self.calc(dict(self.req,themes=['Chirping','Support']))['overall']['total_ratings'],2)
 def test_written_only(self): self.assertEqual(self.calc(dict(self.req,written_only=True))['overall']['rating_score'],5)
 def test_invalid_unknown_override(self):
  with self.assertRaises(ValueError):self.calc(dict(self.req,rating_score=4.5))
 def test_competitor_limits(self):
  with self.assertRaises(ValueError):self.calc(dict(self.req,brands=['BRK','First Alert']))
  with self.assertRaises(ValueError):self.calc(dict(self.req,brands=['Kidde','BRK','First Alert']))
 def test_scope_retailers(self):
  with self.assertRaises(ValueError): self.calc(dict(self.req,retailers=['Costco']))
 def test_bad_date(self):
  for d in ['20261001','2026-02-30','2026-1-1']:
   with self.assertRaises(ValueError):self.calc(dict(self.req,start=d))
 def test_unknown_mapping(self):
  with self.assertRaises(ValueError):self.calc(dict(self.req,models=['invented']))
 def test_duplicate_identity(self):
  with self.assertRaises(ValueError):validate_rows(self.rows+[self.rows[0]])
 def test_invalid_star(self):
  for star in [True,0,6,4.5]:
   r=copy.deepcopy(self.rows);r[0]['Rating']=star
   with self.assertRaises(ValueError):validate_rows(r)
 def test_empty_selection_rejected(self):
  with self.assertRaises(ValueError):self.calc(dict(self.req,retailers=[]))
 def test_injection(self):
  with self.assertRaises(ValueError):self.calc(dict(self.req,group_by=['DROP TABLE']))
  self.assertEqual(spreadsheet_safe('=CMD()'),"'=CMD()")
 def test_sealed_roundtrip_readonly(self):
  with tempfile.TemporaryDirectory() as d:
   p=Path(d);src=p/'source.json';src.write_text(json.dumps(self.rows));db=p/'data.sqlite3';build_snapshot(src,db,sha(src),'test')
   rows,meta,seal=load_snapshot(db);self.assertEqual(len(rows),3)
   c=sqlite3.connect(db.as_uri()+'?mode=ro',uri=True)
   with self.assertRaises(sqlite3.OperationalError):c.execute('DELETE FROM observations')
   c.close()
   with self.assertRaises(FileExistsError):build_snapshot(src,db,sha(src),'test')
 def test_tampering(self):
  with tempfile.TemporaryDirectory() as d:
   p=Path(d);src=p/'source.json';src.write_text(json.dumps(self.rows));db=p/'data.sqlite3';build_snapshot(src,db,sha(src),'test');db.chmod(0o644)
   with db.open('ab') as f:f.write(b'tamper')
   with self.assertRaises(ValueError):load_snapshot(db)
 def test_export_immutable(self):
  with tempfile.TemporaryDirectory() as d:
   out=Path(d)/'report';result,rows=run_report(self.rows,{'release_id':'test','coverage':'Partial'}, {'database_sha256':'test'},self.req);manifest=export_report(result,rows,out)
   self.assertTrue((out/'report.pdf').exists());self.assertEqual(sha(out/'report.pdf'),manifest['files']['report.pdf'])
   with self.assertRaises(FileExistsError): export_report(result,rows,out)

class RealSnapshotTests(unittest.TestCase):
 def test_baseline_parity(self):
  root=Path(__file__).resolve().parents[3]
  snapshot=Path(os.environ.get('KIDDE_REPORT_SNAPSHOT',root/'data/rebuilt-nov11.sqlite3'))
  if not snapshot.exists(): self.skipTest('Real snapshot is external and not distributed with code')
  rows,meta,seal=load_snapshot(snapshot)
  self.assertEqual(len(rows),35465);self.assertEqual(meta['dated_2026'],23068)
  for brand,count,written_count in [('Kidde',15337,12256),('First Alert',4497,3470)]:
   r,_=run_report(rows,meta,seal,{'start':'2026-01-01','end':'2026-11-05','brands':[brand]});self.assertEqual(r['overall']['total_ratings'],count);self.assertEqual(r['overall']['total_reviews'],written_count)
  r,_=run_report(rows,meta,seal,{'start':'2026-01-01','end':'2026-10-31','brands':['Kidde'],'retailers':['Target']});self.assertEqual(r['overall']['total_ratings'],5);self.assertEqual(r['overall']['rating_score'],2.8)
  r,_=run_report(rows,meta,seal,{'start':'2026-10-01','end':'2026-10-31','brands':['Kidde'],'retailers':['Amazon']});self.assertEqual(display(r['overall']['rating_score']),'3.36')
if __name__=='__main__': unittest.main(verbosity=2)
