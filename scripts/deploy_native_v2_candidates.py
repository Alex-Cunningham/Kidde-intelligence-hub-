#!/usr/bin/env python3
"""Prepare by default; explicit external approval file required for isolated Azure candidate write."""
import argparse,csv,hashlib,json,sys,os,io
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
ROOT=Path(__file__).resolve().parents[1]
def digest(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def packet(bundle):
 manifest_bytes=(bundle/'manifest.json').read_bytes();manifest=json.loads(manifest_bytes)
 snapshots={}
 for filename,expected in manifest['files_sha256'].items():
  if Path(filename).name!=filename:raise ValueError('unsafe bundle filename')
  raw=(bundle/filename).read_bytes()
  if hashlib.sha256(raw).hexdigest()!=expected:raise ValueError('bundle hash mismatch')
  snapshots[filename]=raw
 rows=list(csv.DictReader(io.StringIO(snapshots['ReviewExplorer.csv'].decode('utf-8-sig'))))
 if not rows or len(rows)!=manifest['layer_counts']['canonical_candidates'] or len({r['review_key'] for r in rows})!=len(rows):raise ValueError('candidate grain mismatch')
 if len({(r['source_name'],r['destination_instance'],r['external_review_id']) for r in rows})!=len(rows):raise ValueError('duplicate native source identity')
 if any(r.get(k) for r in rows for k in ('review_date','review_submitted_at','review_published_at','model_id','generation')):raise ValueError('unapproved canonical values')
 if any(r['rating'] not in {'1','2','3','4','5'} for r in rows):raise ValueError('invalid discrete candidate rating')
 migrations={p.name:digest(p) for p in (ROOT/'sql/011_v2_product_identity_foundation.sql',ROOT/'sql/012_v2_rating_first_serving.sql',ROOT/'sql/native_v2_candidate_staging.sql')}
 return rows,{'batch_sha256':hashlib.sha256(manifest_bytes).hexdigest(),'expected_candidate_rows':len(rows),'expected_rating_sum':sum(int(r['rating']) for r in rows),'migration_sha256':migrations,'canonical_reviews_inserted':0,'expected_baseline':{'reviews':765,'taxonomy_terms':21,'tables':68,'views':32},'status':'HUMAN_REQUIRED','production_write_executed':False}
def validate_prerequisites(cur):
 required={'product_models':{'model_id':'bigint','governance_status':'varchar'},'reviews':{'review_id':'bigint','external_review_id':'nvarchar','star_rating':'decimal','review_date':'date'},'vw_v2_review_performance':{'review_id':'bigint','review_posted_date':'date','rating_star':'int'}}
 for obj,columns in required.items():
  actual={row[0]:row[1] for row in cur.execute("SELECT c.name,TYPE_NAME(c.system_type_id) FROM sys.columns c WHERE c.object_id=OBJECT_ID(?)",'dbo.'+obj).fetchall()}
  if any(actual.get(name)!=kind for name,kind in columns.items()):raise ValueError('prerequisite column/type contract mismatch: '+obj)

def require_write_approval(settings,approval,plan):
 if settings.allow_azure_sql_writes is not True:raise ValueError('Settings.allow_azure_sql_writes must be true before connection')
 expected={'action':'stage_native_v2_candidates','batch_sha256':plan['batch_sha256'],'server':settings.azure_sql_server,'database':settings.azure_sql_database,'migration_sha256':plan['migration_sha256'],'expected_baseline':plan['expected_baseline']}
 if any(approval.get(k)!=v for k,v in expected.items()) or approval.get('approved') is not True or not approval.get('approved_by'):raise ValueError('approval does not bind exact batch, migrations and destination')

def verified_sql_text(path,expected):
 raw=path.read_bytes()
 if hashlib.sha256(raw).hexdigest()!=expected:raise ValueError('SQL changed after exact-hash approval')
 return raw.decode('utf-8')

def validate_connected_target(cur,settings):
 def normalized(server):
  value=str(server).casefold()
  if value.startswith('tcp:'):value=value[4:]
  if value.endswith(',1433'):value=value[:-5]
  if value.endswith('.database.windows.net'):value=value[:-21]
  return value
 row=cur.execute("SELECT CONVERT(nvarchar(256),SERVERPROPERTY('ServerName')),DB_NAME()").fetchone()
 if not row or normalized(row[0])!=normalized(settings.azure_sql_server) or row[1]!=settings.azure_sql_database:raise ValueError('connected server/database differs from approval')

def assert_release_baseline(cur,expected):
 actual=cur.execute("SELECT (SELECT COUNT_BIG(*) FROM dbo.reviews),(SELECT COUNT_BIG(*) FROM dbo.review_taxonomy_terms),(SELECT COUNT_BIG(*) FROM sys.tables WHERE is_ms_shipped=0),(SELECT COUNT_BIG(*) FROM sys.views WHERE is_ms_shipped=0)").fetchone()
 if tuple(actual)!=tuple(expected[k] for k in ('reviews','taxonomy_terms','tables','views')):raise ValueError('live release baseline differs from approved expected counts')

def baseline_counts(cur):
 return tuple(int(x) for x in cur.execute('SELECT (SELECT COUNT_BIG(*) FROM dbo.reviews),(SELECT COUNT_BIG(*) FROM dbo.review_taxonomy_terms)').fetchone())

def stage_candidate_transaction(conn,settings,rows,plan,sql):
 cur=conn.cursor()
 try:
  validate_connected_target(cur,settings)
  cur.execute('SET XACT_ABORT ON; SET TRANSACTION ISOLATION LEVEL SERIALIZABLE;')
  assert_release_baseline(cur,plan['expected_baseline'])
  before=baseline_counts(cur)
  validate_prerequisites(cur)
  # Refuse pre-existing targets rather than trusting unvalidated schema/triggers on rerun.
  for name in ('native_v2_candidate_batches','native_v2_review_candidates'):
   if cur.execute("SELECT OBJECT_ID(?,N'U')",'dbo.'+name).fetchval() is not None:raise ValueError('candidate target already exists; use read-only postflight or separately reviewed reuse package')
  cur.execute(sql)
  batch=plan['batch_sha256']
  cur.execute("INSERT dbo.native_v2_candidate_batches(batch_sha256,expected_count,status) VALUES(?,?,'quarantined')",batch,len(rows))
  for r in rows:cur.execute('INSERT dbo.native_v2_review_candidates(batch_sha256,review_key,source_name,destination_instance,external_review_id,source_product_id,rating,ui_displayed_posted_date,payload_json) VALUES(?,?,?,?,?,?,?,?,?)',batch,r['review_key'],r['source_name'],r['destination_instance'],r['external_review_id'],r['source_product_id'],int(r['rating']),r['ui_displayed_posted_date'],json.dumps(r))
  actual=cur.execute('SELECT COUNT(*),COUNT(DISTINCT review_key),SUM(CONVERT(BIGINT,rating)),COUNT(review_submission_date),COUNT(model_id) FROM dbo.native_v2_review_candidates WHERE batch_sha256=?',batch).fetchone()
  if tuple(actual)!=(len(rows),len(rows),plan['expected_rating_sum'],0,0):raise ValueError('candidate postflight mismatch; rollback')
  if baseline_counts(cur)!=before:raise ValueError('canonical or taxonomy baseline changed; rollback')
  conn.commit()
 except BaseException:
  conn.rollback()
  raise

def main():
 p=argparse.ArgumentParser();p.add_argument('--bundle',type=Path,required=True);p.add_argument('--approval',type=Path);p.add_argument('--apply',action='store_true');a=p.parse_args();rows,plan=packet(a.bundle)
 if not a.apply:print(json.dumps(plan,indent=2));return
 if os.environ.get('ALLOW_AZURE_SQL_WRITES','').casefold()!='true':raise ValueError('ALLOW_AZURE_SQL_WRITES=true required before connection')
 if not a.approval:raise ValueError('human approval file required before connection')
 approval=json.loads(a.approval.read_text())
 from config.settings import Settings
 from src.database.connection import AzureSqlConnectionFactory
 settings=Settings.from_env()
 require_write_approval(settings,approval,plan)
 sql=verified_sql_text(ROOT/'sql/native_v2_candidate_staging.sql',plan['migration_sha256']['native_v2_candidate_staging.sql'])
 with AzureSqlConnectionFactory(settings).connect() as conn:
  stage_candidate_transaction(conn,settings,rows,plan,sql)
 print(json.dumps({**plan,'production_write_executed':True,'status':'QUARANTINED_CANDIDATES_ONLY'}))
if __name__=='__main__':main()
