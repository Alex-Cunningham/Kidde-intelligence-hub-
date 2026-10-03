import csv,hashlib,io,json,tempfile,unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock,patch
from scripts.deploy_native_v2_candidates import packet,verified_sql_text,validate_connected_target,stage_candidate_transaction,assert_release_baseline
from scripts.deploy_v2_identity_serving_migrations import assert_new_targets_absent

class DeploymentAdversarialTests(unittest.TestCase):
 def setUp(self):self.settings=SimpleNamespace(azure_sql_server='kidde-intelligence-sql.database.windows.net',azure_sql_database='Kidde-Intelligence')
 def row(self):return dict(review_key='a'*64,source_name='Bazaarvoice Native',destination_instance='kidde_native',external_review_id='test',source_product_id='p1',rating='5',ui_displayed_posted_date='2024-01-01',review_date='',review_submitted_at='',review_published_at='',model_id='',generation='')
 def test_connected_target_mismatch_stops_before_mutation(self):
  for target in [('wrong','Kidde-Intelligence'),('kidde-intelligence-sql','wrong')]:
   conn=MagicMock();conn.cursor.return_value.execute.return_value.fetchone.return_value=target
   with self.assertRaises(ValueError):stage_candidate_transaction(conn,self.settings,[self.row()],{'batch_sha256':'a'*64,'expected_rating_sum':5,'expected_baseline':{'reviews':765,'taxonomy_terms':21,'tables':68,'views':32}},'DDL_MARKER')
   conn.commit.assert_not_called();conn.rollback.assert_called_once();self.assertEqual(conn.cursor.return_value.execute.call_count,1)
 def test_azure_logical_and_fqdn_targets_match_exactly(self):
  cur=MagicMock();cur.execute.return_value.fetchone.return_value=('kidde-intelligence-sql','Kidde-Intelligence');validate_connected_target(cur,self.settings)
  cur.execute.return_value.fetchone.return_value=('kidde-intelligence-sql-evil','Kidde-Intelligence')
  with self.assertRaises(ValueError):validate_connected_target(cur,self.settings)
 def test_stale_baseline_rejected_before_mutation(self):
  cur=MagicMock();cur.execute.return_value.fetchone.return_value=(766,21,68,32)
  with self.assertRaises(ValueError):assert_release_baseline(cur,{'reviews':765,'taxonomy_terms':21,'tables':68,'views':32})
 def test_sql_changed_after_approval_is_rejected_and_validated_snapshot_used(self):
  with tempfile.TemporaryDirectory() as tmp:
   p=Path(tmp)/'sql';p.write_text('original');expected=hashlib.sha256(p.read_bytes()).hexdigest();snapshot=verified_sql_text(p,expected);p.write_text('changed');self.assertEqual(snapshot,'original')
   with self.assertRaises(ValueError):verified_sql_text(p,expected)
 def fake_connection(self,after=(765,21),exists=None,actual=(1,1,5,0,0)):
  conn=MagicMock();cur=conn.cursor.return_value;baselines=iter([(765,21),after])
  def execute(sql,*args):
   answer=MagicMock()
   if 'SERVERPROPERTY' in sql:answer.fetchone.return_value=('kidde-intelligence-sql','Kidde-Intelligence')
   elif 'sys.tables' in sql:answer.fetchone.return_value=(765,21,68,32)
   elif 'SELECT (SELECT COUNT_BIG' in sql:answer.fetchone.return_value=next(baselines)
   elif sql.startswith('SELECT OBJECT_ID'):answer.fetchval.return_value=exists
   elif sql.startswith('SELECT COUNT(*),COUNT'):answer.fetchone.return_value=actual
   return answer
  cur.execute.side_effect=execute;return conn
 def test_changed_canonical_or_taxonomy_count_rolls_back_before_commit(self):
  for after in [(766,21),(765,22)]:
   conn=self.fake_connection(after=after)
   with patch('scripts.deploy_native_v2_candidates.validate_prerequisites'),self.assertRaises(ValueError):stage_candidate_transaction(conn,self.settings,[self.row()],{'batch_sha256':'a'*64,'expected_rating_sum':5,'expected_baseline':{'reviews':765,'taxonomy_terms':21,'tables':68,'views':32}},'DDL_MARKER')
   conn.commit.assert_not_called();conn.rollback.assert_called_once()
 def test_existing_target_refuses_unreviewed_reuse_before_ddl(self):
  conn=self.fake_connection(exists=123)
  with patch('scripts.deploy_native_v2_candidates.validate_prerequisites'),self.assertRaises(ValueError):stage_candidate_transaction(conn,self.settings,[self.row()],{'batch_sha256':'a'*64,'expected_rating_sum':5,'expected_baseline':{'reviews':765,'taxonomy_terms':21,'tables':68,'views':32}},'DDL_MARKER')
  self.assertFalse(any(call.args[0]=='DDL_MARKER' for call in conn.cursor.return_value.execute.call_args_list));conn.commit.assert_not_called()
 def test_candidate_mismatch_rolls_back_and_valid_case_commits_once(self):
  bad=self.fake_connection(actual=(2,1,5,0,0))
  with patch('scripts.deploy_native_v2_candidates.validate_prerequisites'),self.assertRaises(ValueError):stage_candidate_transaction(bad,self.settings,[self.row()],{'batch_sha256':'a'*64,'expected_rating_sum':5,'expected_baseline':{'reviews':765,'taxonomy_terms':21,'tables':68,'views':32}},'DDL_MARKER')
  bad.commit.assert_not_called();bad.rollback.assert_called_once()
  good=self.fake_connection()
  with patch('scripts.deploy_native_v2_candidates.validate_prerequisites'):stage_candidate_transaction(good,self.settings,[self.row()],{'batch_sha256':'a'*64,'expected_rating_sum':5,'expected_baseline':{'reviews':765,'taxonomy_terms':21,'tables':68,'views':32}},'DDL_MARKER')
  good.commit.assert_called_once();good.rollback.assert_not_called()
 def test_packet_rejects_resealed_payload_dates_and_source_duplicate(self):
  with tempfile.TemporaryDirectory() as tmp:
   p=Path(tmp)
   def save(rows):
    f=p/'ReviewExplorer.csv'
    with f.open('w',encoding='utf-8-sig',newline='') as h:w=csv.DictWriter(h,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
    (p/'manifest.json').write_text(json.dumps({'files_sha256':{f.name:hashlib.sha256(f.read_bytes()).hexdigest()},'layer_counts':{'canonical_candidates':len(rows)}}))
   for field in ('review_submitted_at','review_published_at'):
    save([{**self.row(),field:'unsupported'}])
    with self.assertRaises(ValueError):packet(p)
   save([self.row(),{**self.row(),'review_key':'b'*64}])
   with self.assertRaises(ValueError):packet(p)
 def test_csv_snapshot_is_not_reread_after_hash_check(self):
  with tempfile.TemporaryDirectory() as tmp:
   p=Path(tmp);row=self.row();buf=io.StringIO();writer=csv.DictWriter(buf,fieldnames=list(row));writer.writeheader();writer.writerow(row);raw=buf.getvalue().encode('utf-8-sig');f=p/'ReviewExplorer.csv';f.write_bytes(raw);(p/'manifest.json').write_text(json.dumps({'files_sha256':{f.name:hashlib.sha256(raw).hexdigest()},'layer_counts':{'canonical_candidates':1}}));original=Path.read_bytes;reads=[]
   def read(path):
    if path==f:
     reads.append(1)
     if len(reads)>1:raise AssertionError('CSV reread after validation')
    return original(path)
   with patch.object(Path,'read_bytes',read):rows,plan=packet(p)
   self.assertEqual(len(reads),1);self.assertEqual(rows[0]['rating'],'5')
 def test_migration_zero_reuse_guard_rejects_named_target_collision(self):
  root=Path(__file__).resolve().parents[1]/'sql';foundation=(root/'011_v2_product_identity_foundation.sql').read_text();serving=(root/'012_v2_rating_first_serving.sql').read_text()
  for collision in ('dbo.product_models','dbo.vw_v2_review_explorer'):
   cur=MagicMock()
   def execute(sql,name):
    answer=MagicMock();answer.fetchval.return_value=42 if name==collision else None;return answer
   cur.execute.side_effect=execute
   with self.assertRaisesRegex(ValueError,'zero-reuse release refused'):assert_new_targets_absent(cur,foundation,serving)
  cur=MagicMock();cur.execute.return_value.fetchval.return_value=None
  tables,views=assert_new_targets_absent(cur,foundation,serving)
  self.assertEqual((len(tables),len(views),len(set(views))),(12,8,8))
  with self.assertRaisesRegex(ValueError,'inventory differs'):assert_new_targets_absent(cur,'CREATE TABLE dbo.x (id int);',serving)
 def test_migration_zero_reuse_guard_rejects_legacy_reviews_index_collision(self):
  root=Path(__file__).resolve().parents[1]/'sql';foundation=(root/'011_v2_product_identity_foundation.sql').read_text();serving=(root/'012_v2_rating_first_serving.sql').read_text()
  cur=MagicMock()
  def execute(sql,name):
   answer=MagicMock()
   answer.fetchval.return_value=1 if 'sys.indexes' in sql and name=='IX_reviews_v2_posted_source_rating' else None
   return answer
  cur.execute.side_effect=execute
  with self.assertRaisesRegex(ValueError,'reviews index already exists; zero-reuse release refused'):
   assert_new_targets_absent(cur,foundation,serving)
if __name__=='__main__':unittest.main()
