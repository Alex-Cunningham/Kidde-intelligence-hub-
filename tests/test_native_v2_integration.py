import csv,json,sqlite3,tempfile,unittest,importlib.util
from pathlib import Path
from unittest.mock import patch,MagicMock
from types import SimpleNamespace
from src.processing.bazaarvoice_staging.v2_integration import canonical_candidates,build

class NativeIntegrationTests(unittest.TestCase):
 def row(self,identity='1',rating=5):
  return dict(review_id=identity,source_product_id='p1',source_brand='Kidde',source_category='Smoke',source_category_id='smoke',ui_displayed_posted_date='2024-01-23',ui_last_moderated_date='2024-01-24',review_collected_at='2026-10-03T00:00:00Z',rating=rating,title='Title',review_text='Full text, with newline\nand Unicode ✓',review_detail_url='/ratingsandreviews/review/'+identity,source_moderation_status='Approved',analytical_date_status='QUARANTINED_UI_POSTED_NOT_PROVEN_SUBMISSION',page_number=1,card_ordinal=1,source_page_sha256='a'*64,record_sha256='b'*64,product_enrichment={'product_evidence_sha256':'c'*64,'catalog_binding_status':'EXACT_SOURCE_CATALOG_ID'})
 def test_deployment_guards_and_migration_packet(self):
  root=Path(__file__).resolve().parents[1]
  spec=importlib.util.spec_from_file_location('candidate_deploy',root/'scripts/deploy_native_v2_candidates.py');module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
  with self.assertRaises(ValueError):module.require_write_approval(SimpleNamespace(allow_azure_sql_writes=False),{}, {})
  cur=MagicMock();cur.execute.return_value.fetchall.return_value=[('review_id','int')]
  with self.assertRaises(ValueError):module.validate_prerequisites(cur)
  spec=importlib.util.spec_from_file_location('migration_deploy',root/'scripts/deploy_v2_identity_serving_migrations.py');migration=importlib.util.module_from_spec(spec);spec.loader.exec_module(migration)
  packet=migration.migration_packet();self.assertEqual(len(packet['migrations']),2);self.assertEqual(packet['canonical_review_delta'],0)
  with self.assertRaises(ValueError):migration.approved(SimpleNamespace(allow_azure_sql_writes=False),{},packet)
 def test_migration_receipt_records_committed_postflight_failure_and_uncertain_execution(self):
  spec=importlib.util.spec_from_file_location('receipt_migration',Path(__file__).resolve().parents[1]/'scripts/deploy_v2_identity_serving_migrations.py');module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
  with tempfile.TemporaryDirectory() as tmp:
   path=Path(tmp)/'receipt.json';entry={'filename':'011.sql','sha256':'a'*64};receipt={'steps':[]};cur=MagicMock();cur.nextset.return_value=False
   def failure():
    saved=json.loads(path.read_text());self.assertEqual(saved['steps'][0]['postflight_status'],'postflight_pending');self.assertTrue(saved['production_write_executed'])
    raise ValueError('secret-sensitive-detail')
   with self.assertRaises(ValueError):module.execute_recorded_step(cur,'SQL',entry,receipt,path,failure)
   saved=json.loads(path.read_text());self.assertEqual(saved['status'],'COMPLETED_SQL_POSTFLIGHT_FAILED');self.assertTrue(saved['steps'][0]['applied']);self.assertNotIn('secret-sensitive-detail',path.read_text())
   receipt={'steps':[]};cur.execute.side_effect=RuntimeError('secret-token')
   with self.assertRaises(RuntimeError):module.execute_recorded_step(cur,'SQL',entry,receipt,path,lambda:{})
   saved=json.loads(path.read_text());self.assertIsNone(saved['production_write_executed']);self.assertEqual(saved['steps'][0]['execution_status'],'execution_outcome_uncertain');self.assertNotIn('secret-token',path.read_text())
 def test_source_identity_and_unknown_canonical_fields(self):
  row=canonical_candidates([self.row()])[0]
  self.assertEqual(len(row['review_key']),64);self.assertIsNone(row['review_date']);self.assertIsNone(row['model_id']);self.assertIsNone(row['generation'])
  self.assertEqual(row['review_text'],self.row()['review_text']);self.assertEqual(row['source_product_id'],'p1')
 def test_duplicates_and_conflicts_never_select_winner(self):
  for rating in (5,1):
   with self.assertRaises(ValueError):canonical_candidates([self.row(),self.row(rating=rating)])
 def test_invalid_ratings_fail_before_serving(self):
  for value in (4.5,0,6,True):
   with self.assertRaises(ValueError):canonical_candidates([self.row(rating=value)])
 def test_local_view_csv_oracle_reconciliation_and_immutable_build(self):
  with tempfile.TemporaryDirectory() as tmp:
   root=Path(tmp);ui=root/'ui';products=root/'products';ui.mkdir();products.mkdir()
   for p in (ui,products):(p/'manifest.json').write_text('{}')
   monthly=[dict(start='2024-01-01',average_rating='3',observed_review_volume=2,one_star_percentage='50',one_two_star_percentage='50',four_five_star_percentage='50',five_star_percentage='50',coverage='observed_only')]
   with patch('src.processing.bazaarvoice_staging.v2_integration.load_enriched',return_value=[self.row(),self.row('2',1)]),patch('src.processing.bazaarvoice_staging.v2_integration.monthly_products',return_value=monthly),patch('src.processing.bazaarvoice_staging.v2_integration.compare_periods',return_value={}):
    out=root/'result';report=build(ui,products,out)
    self.assertEqual(report['average_rating'],'3');self.assertEqual(report['layer_counts']['powerbi_fact'],2)
    with (out/'ReviewExplorer.csv').open(encoding='utf-8-sig',newline='') as f:rows=list(csv.DictReader(f))
    self.assertEqual(rows[0]['review_text'],self.row()['review_text']);self.assertEqual(rows[0]['review_date'],'')
    with sqlite3.connect(out/'v2_native.sqlite') as db:self.assertEqual(db.execute('SELECT COUNT(*), SUM(rating), COUNT(review_posted_date) FROM vw_v2_review_performance').fetchone(),(2,6,0))
    dax=(out/'Measures.dax').read_text()
    self.assertEqual(dax.count('KEEPFILTERS('),4)
    self.assertEqual(dax.count('DIVIDE(COALESCE(CALCULATE('),4)
    for selected_rating in range(1,6):
     selected=[r for r in rows if int(r['rating'])==selected_rating]
     for stars in ({1},{1,2},{4,5},{5}):
      numerator=sum(int(r['rating']) in stars for r in selected)
      self.assertLessEqual(numerator,len(selected))
      if selected:self.assertEqual(numerator/len(selected),1 if selected_rating in stars else 0)
    with self.assertRaises(FileExistsError):build(ui,products,out)
    spec=importlib.util.spec_from_file_location('native_deployment',Path(__file__).resolve().parents[1]/'scripts/deploy_native_v2_candidates.py');module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    candidates,packet=module.packet(out)
    self.assertEqual(packet['expected_candidate_rows'],2);self.assertEqual(packet['status'],'HUMAN_REQUIRED');self.assertFalse(packet['production_write_executed'])
    with (out/'ReviewExplorer.csv').open('a') as f:f.write('tamper')
    with self.assertRaises(ValueError):module.packet(out)
if __name__=='__main__':unittest.main()
