#!/usr/bin/env python3
"""Offline-first exact-hash migration 011/012 release packet. Apply requires separate human approval."""
import argparse,hashlib,json,re,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
ROOT=Path(__file__).resolve().parents[1]
FILES=('011_v2_product_identity_foundation.sql','012_v2_rating_first_serving.sql')
def migration_packet():
 entries=[]
 for name in FILES:
  raw=(ROOT/'sql'/name).read_bytes();text=raw.decode()
  if any(token not in text for token in ('BEGIN TRANSACTION','COMMIT TRANSACTION','ROLLBACK TRANSACTION','SET XACT_ABORT ON')):raise ValueError('missing atomic SQL contract')
  if re.search(r'(?im)^\s*GO\s*$',text):raise ValueError('unsupported SQL batch separator')
  if re.search(r'(?i)\b(?:DELETE|TRUNCATE|DROP TABLE|INSERT INTO dbo.reviews)\b',text):raise ValueError('destructive or review population SQL forbidden')
  entries.append({'filename':name,'sha256':hashlib.sha256(raw).hexdigest()})
 return {'action':'deploy_v2_migrations_011_012','migrations':entries,'order':list(FILES),'canonical_review_delta':0,'taxonomy_population_delta':0,'identity_population_delta':0,'production_write_executed':False,'status':'HUMAN_REQUIRED','expected_baseline':{'reviews':765,'taxonomy_terms':21,'tables':56,'views':24}}
def approved(settings,approval,plan):
 if settings.allow_azure_sql_writes is not True:raise ValueError('repository write guard disabled')
 for key,value in {'action':plan['action'],'migrations':plan['migrations'],'server':settings.azure_sql_server,'database':settings.azure_sql_database,'expected_baseline':plan['expected_baseline']}.items():
  if approval.get(key)!=value:raise ValueError('approval target/hash mismatch')
 if approval.get('approved') is not True or not approval.get('approved_by'):raise ValueError('explicit human approval required')
def persist_receipt(path,receipt):
 temporary=path.with_name(path.name+'.pending')
 temporary.write_text(json.dumps(receipt,indent=2)+'\n')
 temporary.replace(path)

def assert_new_targets_absent(cur,foundation_sql,serving_sql):
 tables=re.findall(r'CREATE TABLE dbo\.([A-Za-z_][A-Za-z0-9_]*)',foundation_sql,re.I)
 views=re.findall(r'CREATE OR ALTER VIEW dbo\.([A-Za-z_][A-Za-z0-9_]*)',serving_sql,re.I)
 if len(tables)!=12 or len(set(tables))!=12 or len(views)!=8 or len(set(views))!=8:raise ValueError('release target inventory differs from approved zero-reuse plan')
 legacy_indexes=re.findall(r'CREATE INDEX ([A-Za-z_][A-Za-z0-9_]*) ON dbo\.reviews\b',foundation_sql,re.I)
 if legacy_indexes!=['IX_reviews_v2_posted_source_rating']:raise ValueError('legacy reviews index inventory differs from approved zero-reuse plan')
 for name in tables:
  if cur.execute("SELECT OBJECT_ID(?,N'U')",'dbo.'+name).fetchval() is not None:raise ValueError('identity target already exists; zero-reuse release refused: '+name)
 for name in views:
  if cur.execute("SELECT OBJECT_ID(?,N'V')",'dbo.'+name).fetchval() is not None:raise ValueError('serving view already exists; zero-reuse release refused: '+name)
 for name in legacy_indexes:
  if cur.execute("SELECT 1 FROM sys.indexes WHERE object_id=OBJECT_ID(N'dbo.reviews') AND name=?",name).fetchval() is not None:raise ValueError('reviews index already exists; zero-reuse release refused: '+name)
 return tables,views

def execute_recorded_step(cur,sql,entry,receipt,path,postflight):
 step={'filename':entry['filename'],'sha256':entry['sha256'],'execution_status':'execution_started','postflight_status':'not_started','applied':None}
 receipt['steps'].append(step)
 receipt['status']='EXECUTION_STARTED_OUTCOME_NOT_YET_KNOWN'
 receipt['production_write_executed']=True if any(s.get('applied') is True for s in receipt['steps']) else None
 persist_receipt(path,receipt)
 try:
  cur.execute(sql)
  while cur.nextset():pass
 except Exception as exc:
  step.update(execution_status='execution_outcome_uncertain',postflight_status='not_run',error_type=type(exc).__name__,error_message='SQL execution or result retrieval failed; commit or rollback outcome must be verified against the target.')
  receipt['status']='EXECUTION_UNCERTAIN_HUMAN_RECONCILIATION_REQUIRED'
  persist_receipt(path,receipt)
  raise
 step.update(execution_status='execution_completed',postflight_status='postflight_pending',applied=True)
 receipt['production_write_executed']=True
 receipt['status']='SQL_COMPLETED_POSTFLIGHT_PENDING'
 persist_receipt(path,receipt)
 try:
  details=postflight()
 except Exception as exc:
  step.update(postflight_status='postflight_error',error_type=type(exc).__name__,error_message='Postflight validation failed after SQL completed; the completed migration has not been rolled back.')
  receipt['status']='COMPLETED_SQL_POSTFLIGHT_FAILED'
  persist_receipt(path,receipt)
  raise
 step.update(postflight_status='postflight_passed',**details)
 receipt['status']='STEP_POSTFLIGHT_PASSED'
 persist_receipt(path,receipt)

def main():
 p=argparse.ArgumentParser();p.add_argument('--apply',action='store_true');p.add_argument('--approval',type=Path);p.add_argument('--receipt',type=Path);a=p.parse_args();plan=migration_packet()
 if not a.apply:print(json.dumps(plan,indent=2));return
 if not a.approval or not a.receipt or a.receipt.exists():raise ValueError('approval and new private receipt path required')
 from config.settings import Settings
 from src.database.connection import AzureSqlConnectionFactory
 settings=Settings.from_env();approved(settings,json.loads(a.approval.read_text()),plan)
 from scripts.deploy_native_v2_candidates import verified_sql_text
 sql_by_name={entry['filename']:verified_sql_text(ROOT/'sql'/entry['filename'],entry['sha256']) for entry in plan['migrations']}
 receipt={'plan':plan,'steps':[],'prior_views':[]}
 with AzureSqlConnectionFactory(settings).connect() as conn:
  # Each SQL migration owns its explicit TRY/TRANSACTION/CATCH; avoid an outer implicit transaction.
  conn.autocommit=True;cur=conn.cursor()
  from scripts.deploy_native_v2_candidates import validate_connected_target,assert_release_baseline
  validate_connected_target(cur,settings)
  assert_release_baseline(cur,plan['expected_baseline'])
  identity_tables,serving_views=assert_new_targets_absent(cur,sql_by_name[FILES[0]],sql_by_name[FILES[1]])
  for name in ('reviews','product_skus','product_families'):
   if cur.execute("SELECT OBJECT_ID(?,N'U')",'dbo.'+name).fetchval() is None:raise ValueError('migration prerequisite absent '+name)
  receipt['database']=cur.execute('SELECT DB_NAME()').fetchval()
  if receipt['database']!=settings.azure_sql_database:raise ValueError('connected database differs from approval')
  receipt['baseline_review_count']=int(cur.execute('SELECT COUNT_BIG(*) FROM dbo.reviews').fetchval())
  receipt['baseline_taxonomy_count']=int(cur.execute('SELECT COUNT_BIG(*) FROM dbo.review_taxonomy_terms').fetchval())
  receipt['baseline_identity_counts']={table:(int(cur.execute('SELECT COUNT_BIG(*) FROM dbo.'+table).fetchval()) if cur.execute("SELECT OBJECT_ID(?,N'U')",'dbo.'+table).fetchval() else 0) for table in identity_tables}
  receipt['prior_views']=[{'name':r[0],'definition':r[1]} for r in cur.execute("SELECT o.name,m.definition FROM sys.objects o JOIN sys.sql_modules m ON m.object_id=o.object_id WHERE o.name LIKE 'vw_v2_%'").fetchall()]
  persist_receipt(a.receipt,receipt)
  for entry in plan['migrations']:
   sql=sql_by_name[entry['filename']]
   before=int(cur.execute('SELECT COUNT_BIG(*) FROM dbo.reviews').fetchval())
   def postflight():
    after=int(cur.execute('SELECT COUNT_BIG(*) FROM dbo.reviews').fetchval())
    if after!=before or after!=receipt['baseline_review_count']:raise ValueError('unexpected canonical review change; stop and inspect receipt')
    if int(cur.execute('SELECT COUNT_BIG(*) FROM dbo.review_taxonomy_terms').fetchval())!=receipt['baseline_taxonomy_count']:raise ValueError('unexpected taxonomy population change')
    if entry['filename'].startswith('011'):
     for table in identity_tables:
      if cur.execute("SELECT OBJECT_ID(?,N'U')",'dbo.'+table).fetchval() is None:raise ValueError('missing identity foundation '+table)
    else:
     for view in serving_views:
      if cur.execute("SELECT OBJECT_ID(?,N'V')",'dbo.'+view).fetchval() is None:raise ValueError('missing serving view '+view)
     from scripts.deploy_native_v2_candidates import validate_prerequisites
     validate_prerequisites(cur)
     for view in ('vw_v2_review_explorer','vw_v2_review_performance'):
      actual=cur.execute('SELECT COUNT_BIG(*),COUNT(DISTINCT review_id) FROM dbo.'+view).fetchone()
      if tuple(actual)!=(before,before):raise ValueError('serving row grain differs from canonical baseline')
    for table,count in receipt['baseline_identity_counts'].items():
     if int(cur.execute('SELECT COUNT_BIG(*) FROM dbo.'+table).fetchval())!=count:raise ValueError('unexpected identity foundation population change')
    return {'review_count':after}
   execute_recorded_step(cur,sql,entry,receipt,a.receipt,postflight)
 receipt['status']='MIGRATIONS_APPLIED_NO_POPULATION';receipt['production_write_executed']=True;persist_receipt(a.receipt,receipt);print(json.dumps({'status':receipt['status'],'canonical_review_delta':0,'taxonomy_population_delta':0}))
if __name__=='__main__':main()
