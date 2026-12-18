"""Fresh-host acceptance: released files only, no provider calls or live writes."""
import argparse,concurrent.futures,hashlib,importlib.util,json,os,platform,re,sqlite3,subprocess,sys,time,zipfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
import setup_contract
s=importlib.util.spec_from_file_location('sealed_archive',ROOT/'tools/team_handover/archive.py');archive=importlib.util.module_from_spec(s);s.loader.exec_module(archive)

def main():
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('--repository',required=True);p.add_argument('--output',type=Path,required=True);p.add_argument('--release',default='host-copy-2026-12-15');p.add_argument('--runtime-only',action='store_true');p.add_argument('--sql-release',default='azure-sql-handoff-2026-12-18');p.add_argument('--setup-release',default='azure-sql-handoff-2026-12-18');a=p.parse_args()
 if platform.system()!='Linux':raise RuntimeError('This acceptance run must use a fresh Linux runner')
 if not re.fullmatch(r'[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+',a.repository):raise ValueError('Invalid repository')
 if a.output.exists():raise FileExistsError(a.output)
 a.output.mkdir(parents=True);downloads=a.output/'downloads';downloads.mkdir();proof=a.output/'fresh-host-report.json'
 report={'schema_version':1,'os':platform.system(),'python':platform.python_version(),'repository':a.repository,'release':a.release,'sql_release':a.sql_release,'setup_release':a.setup_release,'fresh_native_sql_import_performed':False,'runtime_only':a.runtime_only,'source_commit':subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT,text=True).strip(),'mac_files_used':False,'original_service_credentials_used':False,'paid_collection_paused':True,'amazon_paused':True,'live_new_account_deployment_verified':False,'steps':[],'started_utc':time.strftime('%Y-%m-%dT%H:%M:%SZ',time.gmtime())}
 def save():proof.write_text(json.dumps(report,indent=2)+'\n')
 def step(name,fn):
  print('START',name,flush=True);t=time.monotonic()
  try:value=fn();report['steps'].append({'name':name,'passed':True,'seconds':round(time.monotonic()-t,1),'result':value});save();print('PASS',name,flush=True);return value
  except Exception as e:report['steps'].append({'name':name,'passed':False,'error':str(e)[:1500]});save();print('FAIL',name,str(e)[:600],flush=True);return None
 def command(args,cwd=ROOT,env=None):
  r=subprocess.run([str(v) for v in args],cwd=cwd,env=env,capture_output=True,text=True)
  if r.returncode:raise RuntimeError('Command failed: '+str(args[0])+' '+str(args[1])+': '+r.stdout[-1200:]+'\n'+r.stderr[-2200:])
  return r.stdout
 env=dict(os.environ)
 for key in list(env):
  if any(x in key.upper() for x in ['TOKEN','SECRET','API_KEY','ACCESS_KEY']):env.pop(key,None)
 def policy():
  j=json.loads((ROOT/'tools/provider_runtime/config/execution-policy.json').read_text());assert j['paid_collection_paused'] is True and j['amazon_paused'] is True
  assert not Path('/Users/millicenthillson').exists()
  body=(ROOT/'docs/handover/CODEX_SETUP_PROMPT.txt').read_bytes();md=(ROOT/'CODEX_SETUP_PROMPT.md').read_text().split('```text\n',1)[1].split('```',1)[0].encode();assert body==md
  command(['git','show','origin/weekly-provider-state:provider-credit-state.json'])
  return {'pauses_verified':True,'separate_control_branch_available':True,'exact_prompt_sha256':hashlib.sha256(body).hexdigest()}
 if step('prompt_and_pause_controls',policy) is None:return 1
 def current_setup():
  command(['gh','release','download',a.setup_release,'--repo',a.repository,'--pattern','setup-prompt-index.json','--dir',downloads])
  if (downloads/'setup-prompt-index.json').read_bytes()!=(ROOT/'docs/handover/setup-prompt-index.json').read_bytes():raise ValueError('Current setup index does not match checkout')
  setup=json.loads((downloads/'setup-prompt-index.json').read_text())
  for item in setup['files']:
   if Path(item['file']).name!=item['file']:raise ValueError('Unsafe setup asset filename')
   command(['gh','release','download',a.setup_release,'--repo',a.repository,'--pattern',item['file'],'--dir',downloads])
  return setup_contract.verify_prompt(ROOT,downloads,setup)
 if step('download_current_prompt_and_sop',current_setup) is None:return 1
 def download():
  command(['gh','release','download',a.release,'--repo',a.repository,'--pattern','archive-index.json','--dir',downloads])
  index=json.loads((downloads/'archive-index.json').read_text());assert (downloads/'archive-index.json').read_bytes()==(ROOT/'docs/handover/archive-index.json').read_bytes()
  assert len(index['archives'])==20
  def one(v):
   assert Path(v['file']).name==v['file']
   command(['gh','release','download',a.release,'--repo',a.repository,'--pattern',v['file'],'--dir',downloads]);f=downloads/v['file'];assert f.stat().st_size==v['bytes'];assert archive.sha(f)==v['sha256'];print('DOWNLOADED',v['file'],flush=True);return {'file':v['file'],'bytes':v['bytes'],'sha256':v['sha256']}
  selected=[v for v in index['archives'] if not a.runtime_only or v['file'] in ['core-system.zip','saved-report-files.zip']]
  with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:assets=list(pool.map(one,selected))
  return {'downloaded_archives':len(assets),'bytes':sum(x['bytes'] for x in assets),'assets':assets,'index_sha256':archive.sha(downloads/'archive-index.json')}
 if step('download_all_published_assets',download) is None:return 1
 index=json.loads((downloads/'archive-index.json').read_text())
 def verify():
  results=[]
  for v in index['archives']:
   if a.runtime_only and v['file'] not in ['core-system.zip','saved-report-files.zip']:continue
   dest=a.output/'extracted'/v['file'].removesuffix('.zip') if v['file'] in ['core-system.zip','saved-report-files.zip'] else None
   r=archive.verify(downloads/v['file'],v['sha256'],dest);results.append({'file':v['file'],**r});print('VERIFIED',v['file'],r['verified_files'],flush=True)
  return {'archives_verified':len(results),'files_verified':sum(r['verified_files'] for r in results),'extracted_runtime_archives':2,'details':results}
 if step('verify_every_archive_member',verify) is None:return 1
 def sql_supplement():
  command(['gh','release','download',a.sql_release,'--repo',a.repository,'--pattern','azure-sql-archive-index.json','--dir',downloads])
  if (downloads/'azure-sql-archive-index.json').read_bytes()!=(ROOT/'docs/handover/azure-sql/azure-sql-archive-index.json').read_bytes():raise ValueError('SQL supplement index differs from checkout')
  sql_index=json.loads((downloads/'azure-sql-archive-index.json').read_text())
  if len(sql_index['archives'])!=1:raise ValueError('Expected one SQL supplement archive')
  item=sql_index['archives'][0]
  if item['file']!='azure-sql-handoff.zip':raise ValueError('Unexpected SQL asset filename')
  command(['gh','release','download',a.sql_release,'--repo',a.repository,'--pattern',item['file'],'--dir',downloads])
  f=downloads/item['file']
  if f.stat().st_size!=item['bytes']:raise ValueError('SQL archive size differs')
  dest=a.output/'extracted/azure-sql-handoff';r=archive.verify(f,item['sha256'],dest)
  return {'archive_bytes':f.stat().st_size,'archive_sha256':archive.sha(f),'archive_verification':r,**setup_contract.verify_sql(ROOT,dest/'payload/azure-sql')}
 if step('download_sql_supplement_and_replay_restore_evidence',sql_supplement) is None:return 1
 core=a.output/'extracted/core-system/payload/core';objects=a.output/'extracted/saved-report-files/payload/report-objects';prepared=a.output/'prepared'
 def validate_core():
  m=json.loads((core/'core-manifest.json').read_text())
  for item in m['files']:
   f=core/item['name'];assert archive.sha(f)==item['sha256'] and f.stat().st_size==item['bytes']
  databases=[]
  for f in core.glob('*.sqlite3'):
   c=sqlite3.connect(f.resolve().as_uri()+'?mode=ro',uri=True);assert c.execute('PRAGMA integrity_check').fetchone()[0]=='ok';c.close();databases.append(f.name)
  accepted=json.loads((core/'accepted-model-data.json').read_text());assert len(accepted['rows'])==38699
  with zipfile.ZipFile(core/'Kidde-Shipping-2026-12-15.pbix') as z:assert 'DataModel' in z.namelist();assert z.getinfo('DataModel').file_size>1000000
  return {'sqlite_integrity_passed':databases,'accepted_source_rows':len(accepted['rows']),'accepted_release':accepted['release'],'pbix_includes_model':True}
 if step('core_databases_and_dashboard_backup',validate_core) is None:return 1
 def prepare():
  config={'github_repository':'handover-fixture/private-copy','reporting_project_id':'appgprj_aabbccddeeff112233','support_project_id':'appgprj_ffeeddccbbaa332211','restore_admin_email':'new-host@truepointagency.com','verified_identity_map':{'reporting':{},'support':{}},'dashboard_url':'https://app.powerbi.com/groups/fixture/reports/new','manual_url':'https://example.com/new-host-manual','reporting_site_url':'https://reporting-fixture.chatgpt.site','support_site_url':'https://support-fixture.chatgpt.site'}
  cfg=a.output/'new-host-fixture.json';cfg.write_text(json.dumps(config))
  command([sys.executable,'tools/team_handover/prepare_new_host.py','--config',cfg,'--core',core,'--report-objects',objects,'--output',prepared],env=env)
  assert not json.loads((prepared/'RUNTIME_SETUP.json').read_text())['runner_automatically_started']
  return {'prepared_under_distinct_fixture_ids':True,'live_sites_created':False,'runner_paused':True}
 if step('prepare_from_downloaded_backups',prepare) is None:return 1
 def rehearsal():
  text=command(['node','tools/team_handover/rehearse_restore.mjs',prepared],env=env);return {'sites':[json.loads(line) for line in text.splitlines() if line.startswith('{')]}
 step('full_data_restore_and_access_rehearsal',rehearsal)
 step('offline_installation_checks',lambda:{'output':command([sys.executable,'tools/team_handover/hub.py','test'],env=env)[-1000:]})
 def support_build():
  site=prepared/'support-site';command(['npm','run','build'],site,env);command(['npm','run','validate'],site,env);return {'built':True,'artifact_validated':True}
 step('prepared_support_build',support_build)
 def reporting_build():
  site=prepared/'reporting-site';command(['pnpm','install','--frozen-lockfile'],site,env);command(['pnpm','run','build'],site,env)
  assert (site/'dist/server/index.js').exists();return {'pinned_dependencies_installed':True,'worker_build_produced':True}
 step('prepared_reporting_clean_install_and_build',reporting_build)
 def report_export():
  out=a.output/'local-report';command([sys.executable,'tools/local_reporting/report_engine.py','report','--snapshot',core/'rebuilt-nov11.sqlite3','--request',ROOT/'tools/local_reporting/example-request.json','--output',out],env=env)
  manifest=json.loads((out/'manifest.json').read_text())
  for name,sha in manifest['files'].items():assert archive.sha(out/name)==sha
  assert any(out.glob('*.pdf')) and any(out.glob('*.csv'));return {'pdf_and_csv_created':True,'output_hashes_verified':True,'snapshot_used':'sealed historical November mirror, not current dashboard source'}
 step('local_report_from_downloaded_snapshot',report_export)
 report['runtime_setup_passed']=all(s['passed'] for s in report['steps']);report['portable_setup_passed']=report['runtime_setup_passed'] and not a.runtime_only;report['all_release_archives_tested']=not a.runtime_only;report['total_backup_archives_verified']=3 if a.runtime_only else 21;report['live_acceptance_blockers']=['Independent GitHub/ChatGPT/Microsoft sign-ins not available in this runner','New-account Azure SQL import and identity binding not exercised; downloaded backup and sealed prior native restore evidence verified','New-account Site publication, Power BI refresh, plugin grant and webhook/email delivery not exercised','Paid collection and Amazon deliberately paused'];save();print(json.dumps({'portable_setup_passed':report['portable_setup_passed'],'runtime_setup_passed':report['runtime_setup_passed'],'runtime_only':a.runtime_only,'live_new_account_deployment_verified':False,'report':str(proof)}),flush=True);return 0 if report['runtime_setup_passed'] else 1
if __name__=='__main__':raise SystemExit(main())
