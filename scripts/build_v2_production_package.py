#!/usr/bin/env python3
"""Build a safe, exact-hash release packet offline. This program never connects or applies SQL."""
import argparse,csv,hashlib,json,re,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from scripts.deploy_native_v2_candidates import packet
from scripts.deploy_v2_identity_serving_migrations import migration_packet

def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()
def write(path,value):path.write_text(json.dumps(value,indent=2,sort_keys=True)+'\n')
def verified_rows(bundle,fact="ReviewExplorer.csv"):
 m=json.loads((bundle/'manifest.json').read_text())
 for name,digest in m['files_sha256'].items():
  if Path(name).name!=name or sha(bundle/name)!=digest:raise ValueError('source bundle hash/filename mismatch')
 with (bundle/fact).open(encoding='utf-8-sig',newline='') as h:rows=list(csv.DictReader(h))
 return m,rows

def eligibility(native,network):
 if len({(r['source_name'],r['destination_instance'],r['external_review_id']) for r in native})!=len(native):raise ValueError('duplicate native source identity')
 if any(r.get(k) for r in native for k in ('review_date','review_submitted_at','review_published_at','model_id','generation')):raise ValueError('unapproved native date/model values')
 if any(r['rating'] not in {'1','2','3','4','5'} for r in native+network):raise ValueError('invalid discrete rating')
 if len({r['review_key'] for r in network})!=len(network):raise ValueError('duplicate destination observation identity')
 return {'primary_native_source_candidates':len(native),'primary_source_products':len({r['source_product_key'] for r in native}),'primary_rating_sum':sum(int(r['rating']) for r in native),'new_approved_canonical_review_rows':0,'approved_model_or_generation_rows':0,'network_destination_observations_local':len(network),'network_destination_rows_authorized_for_azure':0,'network_canonical_only_eligible_rows':0,'network_canonical_only_unique_count':None,'global_unique_canonical_review_count':None,'archive_candidate_rows_in_release':0}

def build(native_bundle,network_bundle,preflight,out):
 native_m,native=verified_rows(native_bundle);network_m,network=verified_rows(network_bundle,"NetworkReviewExplorer.csv")
 _,candidate=packet(native_bundle);migration=migration_packet();counts=eligibility(native,network)
 baseline=json.loads(preflight.read_text())
 if baseline['status']!='READ_ONLY_PREFLIGHT_PASSED_WITH_RELEASE_CONDITIONS' or baseline['production_sql_writes_executed'] is not False:raise ValueError('invalid read-only preflight')
 if baseline['server'] not in ('kidde-intelligence-sql','kidde-intelligence-sql.database.windows.net') or baseline['database']!='Kidde-Intelligence':raise ValueError('preflight destination mismatch')
 if baseline['baseline']['reviews']!=765 or baseline['baseline']['tables']!=56 or baseline['baseline']['views']!=24:raise ValueError('baseline changed; revise expected release counts')
 if (len(native),len(network))!=(4450,909):raise ValueError('source cohort changed; new release review required')
 if baseline['migration011']['table_collisions'] or baseline['migration011']['index_name_collisions'] or baseline['migration012']['view_collisions']:raise ValueError('object or index reuse requires separately reviewed drift package')
 for name,digest in candidate['migration_sha256'].items():
  if baseline['sql_sha256'].get(name)!=digest:raise ValueError('preflight SQL hash differs from release')
 identity=re.findall(r'CREATE TABLE dbo\.([A-Za-z_][A-Za-z0-9_]*)',(ROOT/'sql/011_v2_product_identity_foundation.sql').read_text())
 views=re.findall(r'CREATE OR ALTER VIEW dbo\.([A-Za-z_][A-Za-z0-9_]*)',(ROOT/'sql/012_v2_rating_first_serving.sql').read_text())
 if len(identity)!=12 or len(views)!=8:raise ValueError('migration object contract changed')
 target={'server':'kidde-intelligence-sql.database.windows.net','database':baseline['database']}
 artifacts=['sql/011_v2_product_identity_foundation.sql','sql/012_v2_rating_first_serving.sql','sql/native_v2_candidate_staging.sql','sql/native_v2_candidate_withdrawal.sql','sql/native_v2_deployment_preflight.sql','sql/native_v2_deployment_postflight.sql','scripts/deploy_v2_identity_serving_migrations.py','scripts/deploy_native_v2_candidates.py','scripts/build_v2_production_package.py','docs/V2_DEPLOYMENT_AUTHORIZATION_V6_2026-10-03.md']
 result={'schema_version':1,'status':'HUMAN_REQUIRED','production_write_executed':False,'package_builder_connects_to_azure':False,'target':target,'preflight':{'path':str(preflight.relative_to(ROOT)),'sha256':sha(preflight),'observed_utc':baseline['timestamp_utc'],'must_recheck_at_execution':True},'source_bundles':{'native_manifest_sha256':sha(native_bundle/'manifest.json'),'network_manifest_sha256':sha(network_bundle/'manifest.json')},'counts':counts,'expected_create_reuse':{'migration011':{'create_tables':12,'reuse_tables':0,'create_explicit_indexes':12,'identity_rows_inserted':0,'tables_after':68},'migration012':{'create_views':8,'replace_existing_views':0,'views_after':32,'materialized_rows_inserted':0,'existing_canonical_reviews_served_expected':765,'serving_count_status':'conditional_acceptance_target_not_live_verified','rated_reviews_served':None},'native_candidate_step':{'create_tables':2,'reuse_tables':0,'batch_rows_inserted':1,'review_candidates_inserted':4450,'review_candidates_reused':0,'tables_after':70,'views_after':32},'production_canonical_reviews_before':765,'production_canonical_reviews_after':765,'taxonomy_terms_before_and_after':21},'identity_tables':identity,'serving_views':views,'migration_plan':migration,'candidate_plan':candidate,'artifacts_sha256':{name:sha(ROOT/name) for name in artifacts},'blocked_population_steps':{'approved_product_identity_population':'0 eligible; source catalog matches are descriptive evidence, not approval','canonical_historical_review_population':'0 eligible under current release; native submitted dates/model governance unresolved, network original identity unresolved','network_destination_population':'909 retained locally; no Azure destination adapter or approval in this package','archive_population':'4470 archive retained separately; no archive rows in this release'},'release_boundary':'Migrations and isolated candidates require separate exact-hash approvals. The package does not promote candidates or repoint Power BI.'}
 out.mkdir(parents=True,exist_ok=False)
 write(out/'release.json',result)
 write(out/'migration_approval_TEMPLATE.json',{'approved':False,'approved_by':None,**target,'action':migration['action'],'migrations':migration['migrations'],'expected_baseline':migration['expected_baseline']})
 write(out/'candidate_approval_TEMPLATE.json',{'approved':False,'approved_by':None,**target,'action':'stage_native_v2_candidates','batch_sha256':candidate['batch_sha256'],'migration_sha256':candidate['migration_sha256'],'expected_baseline':candidate['expected_baseline']})
 batch=candidate['batch_sha256']
 post="""/* SELECT-only release acceptance; no deployment or mutation. Run only after separately approved steps. */
SELECT DB_NAME() AS database_name, CONVERT(nvarchar(256),SERVERPROPERTY('ServerName')) AS server_name;
IF DB_NAME()<>N'Kidde-Intelligence' THROW 50200,'Wrong database.',1;
IF (SELECT COUNT_BIG(*) FROM dbo.reviews)<>765 THROW 50201,'Canonical baseline changed.',1;
IF (SELECT COUNT_BIG(*) FROM dbo.review_taxonomy_terms)<>21 THROW 50202,'Taxonomy changed.',1;
"""
 for table in identity:post+=f"IF OBJECT_ID(N'dbo.{table}',N'U') IS NULL THROW 50203,'Missing identity table.',1;\nIF EXISTS(SELECT 1 FROM dbo.{table}) THROW 50204,'Unexpected identity population.',1;\n"
 for view in views:post+=f"IF OBJECT_ID(N'dbo.{view}',N'V') IS NULL THROW 50205,'Missing serving view.',1;\n"
 post+="""SELECT COUNT_BIG(*) AS explorer_rows,COUNT(DISTINCT review_id) AS distinct_reviews FROM dbo.vw_v2_review_explorer;
IF (SELECT COUNT_BIG(*) FROM dbo.vw_v2_review_explorer)<>765 OR (SELECT COUNT(DISTINCT review_id) FROM dbo.vw_v2_review_explorer)<>765 THROW 50206,'Serving population or join multiplication mismatch.',1;
SELECT COUNT_BIG(*) AS performance_rows,SUM(CONVERT(bigint,rated_review_count)) AS rated_volume,SUM(CONVERT(bigint,rating_star)) AS rating_sum FROM dbo.vw_v2_review_performance;
IF (SELECT COUNT_BIG(*) FROM dbo.vw_v2_review_performance)<>765 OR (SELECT COUNT(DISTINCT review_id) FROM dbo.vw_v2_review_performance)<>765 THROW 50207,'Performance grain changed.',1;
"""
 (out/'postflight_migrations_SELECT_ONLY.sql').write_text(post)
 candidate_sql=(ROOT/'sql/native_v2_deployment_postflight.sql').read_text().replace('DECLARE @batch CHAR(64)=NULL;',f"DECLARE @batch CHAR(64)='{batch}';")
 candidate_sql+="\nIF (SELECT COUNT_BIG(*) FROM dbo.reviews)<>765 THROW 50208,'Candidate step changed canonical baseline.',1;\n"
 candidate_sql+="IF (SELECT COUNT_BIG(*) FROM dbo.native_v2_candidate_batches WHERE batch_sha256=@batch AND status='quarantined' AND expected_count=4450)<>1 THROW 50209,'Batch status/count mismatch.',1;\n"
 candidate_sql+="SELECT source_name,destination_instance,COUNT_BIG(*) AS observed_candidates,COUNT(DISTINCT source_product_id) AS observed_products FROM dbo.native_v2_review_candidates WHERE batch_sha256=@batch GROUP BY source_name,destination_instance;\n"
 (out/'postflight_candidates_SELECT_ONLY.sql').write_text(candidate_sql)
 write(out/'package_files_sha256.json',{p.name:sha(p) for p in sorted(out.iterdir())})
 return result
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--native-bundle',type=Path,required=True);p.add_argument('--network-bundle',type=Path,required=True);p.add_argument('--preflight',type=Path,required=True);p.add_argument('--out',type=Path,required=True);a=p.parse_args();r=build(a.native_bundle.resolve(),a.network_bundle.resolve(),a.preflight.resolve(),a.out);print(json.dumps({'status':r['status'],'counts':r['counts'],'production_write_executed':False}))
