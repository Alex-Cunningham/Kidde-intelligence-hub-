#!/usr/bin/env python3
"""Prepare by default; explicit external approval file required for isolated Azure candidate write."""
import argparse,csv,hashlib,json,sys,os
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
ROOT=Path(__file__).resolve().parents[1]
def digest(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def packet(bundle):
 manifest=json.loads((bundle/'manifest.json').read_text())
 for filename,expected in manifest['files_sha256'].items():
  if digest(bundle/filename)!=expected:raise ValueError('bundle hash mismatch')
 with (bundle/'ReviewExplorer.csv').open(encoding='utf-8-sig',newline='') as f:rows=list(csv.DictReader(f))
 if len(rows)!=manifest['layer_counts']['canonical_candidates'] or len({r['review_key'] for r in rows})!=len(rows):raise ValueError('candidate grain mismatch')
 if any(r['review_date'] or r['model_id'] or r['generation'] for r in rows):raise ValueError('unapproved canonical values')
 migrations={p.name:digest(p) for p in (ROOT/'sql/011_v2_product_identity_foundation.sql',ROOT/'sql/012_v2_rating_first_serving.sql',ROOT/'sql/native_v2_candidate_staging.sql')}
 return rows,{'batch_sha256':digest(bundle/'manifest.json'),'expected_candidate_rows':len(rows),'expected_rating_sum':sum(int(r['rating']) for r in rows),'migration_sha256':migrations,'canonical_reviews_inserted':0,'status':'HUMAN_REQUIRED','production_write_executed':False}
def validate_prerequisites(cur):
 required={'product_models':{'model_id':'bigint','governance_status':'varchar'},'reviews':{'review_id':'bigint','external_review_id':'nvarchar','star_rating':'decimal','review_date':'date'},'vw_v2_review_performance':{'review_id':'bigint','review_posted_date':'date','rating_star':'int'}}
 for obj,columns in required.items():
  actual={row[0]:row[1] for row in cur.execute("SELECT c.name,TYPE_NAME(c.system_type_id) FROM sys.columns c WHERE c.object_id=OBJECT_ID(?)",'dbo.'+obj).fetchall()}
  if any(actual.get(name)!=kind for name,kind in columns.items()):raise ValueError('prerequisite column/type contract mismatch: '+obj)

def require_write_approval(settings,approval,plan):
 if settings.allow_azure_sql_writes is not True:raise ValueError('Settings.allow_azure_sql_writes must be true before connection')
 expected={'action':'stage_native_v2_candidates','batch_sha256':plan['batch_sha256'],'server':settings.azure_sql_server,'database':settings.azure_sql_database,'migration_sha256':plan['migration_sha256']}
 if any(approval.get(k)!=v for k,v in expected.items()) or approval.get('approved') is not True or not approval.get('approved_by'):raise ValueError('approval does not bind exact batch, migrations and destination')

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
 with AzureSqlConnectionFactory(settings).connect() as conn:
  cur=conn.cursor()
  try:
   cur.execute('SET XACT_ABORT ON; SET TRANSACTION ISOLATION LEVEL SERIALIZABLE;')
   for obj in ('product_models','reviews'):
    if cur.execute('SELECT OBJECT_ID(?,N\'U\')','dbo.'+obj).fetchval() is None:raise ValueError('migration prerequisites absent')
   if cur.execute("SELECT OBJECT_ID(N'dbo.vw_v2_review_performance',N'V')").fetchval() is None:raise ValueError('migration012 absent; deploy and validate separately')
   validate_prerequisites(cur)
   cur.execute((ROOT/'sql/native_v2_candidate_staging.sql').read_text())
   batch=plan['batch_sha256']
   if cur.execute('SELECT COUNT(*) FROM dbo.native_v2_candidate_batches WHERE batch_sha256=?',batch).fetchval():raise ValueError('batch already present; inspect postflight, do not overwrite')
   cur.execute("INSERT dbo.native_v2_candidate_batches(batch_sha256,expected_count,status) VALUES(?,?,'quarantined')",batch,len(rows))
   for r in rows:cur.execute('INSERT dbo.native_v2_review_candidates(batch_sha256,review_key,source_name,destination_instance,external_review_id,source_product_id,rating,ui_displayed_posted_date,payload_json) VALUES(?,?,?,?,?,?,?,?,?)',batch,r['review_key'],r['source_name'],r['destination_instance'],r['external_review_id'],r['source_product_id'],int(r['rating']),r['ui_displayed_posted_date'],json.dumps(r))
   actual=cur.execute('SELECT COUNT(*),COUNT(DISTINCT review_key),SUM(CONVERT(BIGINT,rating)),COUNT(review_submission_date),COUNT(model_id) FROM dbo.native_v2_review_candidates WHERE batch_sha256=?',batch).fetchone()
   if tuple(actual)!=(len(rows),len(rows),plan['expected_rating_sum'],0,0):raise ValueError('postflight mismatch; rollback')
   conn.commit()
  except BaseException:conn.rollback();raise
 print(json.dumps({**plan,'production_write_executed':True,'status':'QUARANTINED_CANDIDATES_ONLY'}))
if __name__=='__main__':main()
