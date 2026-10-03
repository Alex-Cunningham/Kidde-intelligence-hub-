import csv,json,tempfile,unittest,importlib.util,sqlite3
from pathlib import Path
from src.processing.bazaarvoice_staging.stage import stage,sha256
from src.intelligence.bazaarvoice_local_serving import build_database
ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('network_export',ROOT/'scripts/build_network_v2_evidence.py');module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
class NetworkEvidenceTests(unittest.TestCase):
 def setUp(self):
  self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name);self.source=self.root/'network.csv';self.catalog=self.root/'catalog.csv';self.catalog.write_text('Product ID\np1\n')
  fields=['Network Destination (Destination Instance)','Product Name','Review First Moderated Date','Overall Rating','Review Title','Review Text','Product ID','UPC','EAN','Review ID','Review Submission Date']
  self.rows=[dict(zip(fields,[dest,'Source name','2026-08-02 01:02:03',rating,'Title','Text with comma,\nUnicode ✓','p1','','','sameid','2026-08-01 23:45:00'])) for dest,rating in [('retailerA','5.0'),('retailerB','1')]]
  with self.source.open('w',newline='') as f:w=csv.DictWriter(f,fieldnames=fields);w.writeheader();w.writerows(self.rows)
  stage(native_paths=[],network_paths=[self.source],catalog_path=self.catalog,output_root=self.root/'stages',run_id='one')
  self.db=self.root/'serving.sqlite';meta=build_database([self.root/'stages/one'],self.db);self.report=self.root/'report.json';self.report.write_text(json.dumps({'build':meta}));self.ui=self.root/'ui.json';self.ui.write_text(json.dumps({'reports':[{'dateFilterLabel':'Content publish date'}]}))
 def tearDown(self):self.temp.cleanup()
 def test_roundtrip_grain_destination_product_dates_dax_and_monthly(self):
  out=self.root/'bundle';receipt=module.build(self.db,self.report,out,self.ui)
  self.assertEqual(receipt['fact_rows'],2);self.assertEqual(receipt['distinct_source_product_keys'],2);self.assertEqual(receipt['rating_sum'],6)
  with (out/'NetworkReviewExplorer.csv').open(encoding='utf-8-sig',newline='') as f:rows=list(csv.DictReader(f))
  self.assertEqual(len({r['review_key'] for r in rows}),2);self.assertEqual(len({r['source_product_key'] for r in rows}),2)
  for r in rows:
   original=next(x for x in self.rows if x['Network Destination (Destination Instance)']==r['destination_instance'])
   self.assertEqual(r['review_text'],original['Review Text']);self.assertEqual(r['review_submission_raw'],original['Review Submission Date']);self.assertEqual(r['review_submission_date'],'2026-08-01');self.assertEqual(r['review_published_at'],'');self.assertEqual(r['model_id'],'');self.assertEqual(r['mapping_status'],'network_product_id_unmapped');self.assertEqual(len(json.loads(r['evidence_lineage_json'])),1)
  with (out/'NetworkMonthlyTrend.csv').open(encoding='utf-8-sig',newline='') as f:months=list(csv.DictReader(f))
  self.assertEqual(len(months),34);self.assertEqual(sum(int(r['observed_review_volume'] or 0) for r in months),2);self.assertEqual(months[0]['observed_review_volume'],'')
  dax=(out/'NetworkMeasures.dax').read_text();self.assertEqual(dax.count('KEEPFILTERS('),4);self.assertEqual(dax.count('COALESCE('),4)
  self.assertIn('prior September',receipt['report_filter_receipt_scope']);self.assertFalse(receipt['native_union'])
  with self.assertRaises(FileExistsError):module.build(self.db,self.report,out,self.ui)
 def test_resealed_invalid_serving_values_rejected_against_raw(self):
  original=self.db.read_bytes()
  for field,value in [('rating','4.5'),('rating','4'),('submitted_date','2025-01-01'),('first_moderated_raw','2025-01-01'),('source_product_id','wrong')]:
   self.db.write_bytes(original)
   with sqlite3.connect(self.db) as con:con.execute('UPDATE reviews SET '+field+'=?',(value,))
   report=json.loads(self.report.read_text());report['build']['database_sha256']=sha256(self.db);self.report.write_text(json.dumps(report))
   out=self.root/'rejected'
   with self.assertRaises(ValueError):module.build(self.db,self.report,out,self.ui)
   self.assertFalse(out.exists())
 def test_changed_database_and_unverified_filter_receipt_rejected(self):
  self.ui.write_text(json.dumps({'reports':[{'dateFilterLabel':'other'}]}))
  with self.assertRaises(ValueError):module.build(self.db,self.report,self.root/'out',self.ui)
  with self.db.open('ab') as f:f.write(b'tamper')
  with self.assertRaises(ValueError):module.build(self.db,self.report,self.root/'out')
if __name__=='__main__':unittest.main()
