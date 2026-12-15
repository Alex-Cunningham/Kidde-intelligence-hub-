"""Prepare source and sealed browser restore payloads for a new owner's Sites."""
import argparse,base64,hashlib,json,re,shutil,sqlite3
from urllib.parse import urlparse
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
OLD={'reporting':'appgprj_6af5e0f712588191b86a4983442a893f','support':'appgprj_6af686d7594081918cb0c743bd5e714f'}

def prepare(config,core,objects,out):
 out=Path(out)
 if out.exists():raise FileExistsError(out)
 if not re.fullmatch(r'[^/\s]+/[^/\s]+',config['github_repository']) or config['github_repository'].lower()=='alex-cunningham/kidde-intelligence-hub-':raise ValueError('Supply the new owner/repository copy')
 for key in ['dashboard_url','manual_url','reporting_site_url','support_site_url']:
  u=urlparse(config.get(key,''))
  if u.scheme!='https' or not u.netloc or u.username or u.password:raise ValueError('Supply a verified HTTPS '+key)
 if urlparse(config['dashboard_url']).hostname!='app.powerbi.com':raise ValueError('Use the new Power BI report URL')
 if any(old in config['dashboard_url'] for old in ['b4918716-5cb3-4644-bacd-a541bd3f8935']):raise ValueError('Use a newly published report, not the original report URL')
 if any(urlparse(config[k]).hostname in ['kidde-dashboard-support.truepoint-co-5031.chatgpt.site','kidde-intelligence-reporting.truepoint-co-5031.chatgpt.site'] for k in ['reporting_site_url','support_site_url']):raise ValueError('Use newly created Site URLs')
 email=config['restore_admin_email'].lower()
 if not re.fullmatch(r'[^\s@]+@truepointagency\.com',email):raise ValueError('A permitted TruePoint administrator email is required')
 for label in OLD:
  pid=config[label+'_project_id']
  if not isinstance(pid,str) or not re.fullmatch(r'appgprj_[a-f0-9]+',pid) or pid in OLD.values():raise ValueError('Create a new Site in the new account first; original Site IDs are refused')
 out.mkdir(parents=True)
 for label in OLD:
  dst=out/(label+'-site');shutil.copytree(ROOT/f'tools/{label}_service',dst,ignore=shutil.ignore_patterns('node_modules','.git','.secrets','.bridge-state','.env*','dist','.sites-runtime','.wrangler','__pycache__'))
  hp=dst/'.openai/hosting.json';hosting=json.loads(hp.read_text());hosting['project_id']=config[label+'_project_id'];hp.write_text(json.dumps(hosting,indent=2)+'\n')
  con=sqlite3.connect(Path(core,label+'-hosted.sqlite3').resolve().as_uri()+'?mode=ro',uri=True)
  names=['releases','observations','import_batches','reports'] if label=='reporting' else ['requests','events','webhook_deliveries']
  tables=[];payload=[]
  mapping=config.get('verified_identity_map',{}).get(label,{})
  for name in names:
   cols=[x[1] for x in con.execute('PRAGMA table_info("'+name+'")')];rows=[dict(zip(cols,row)) for row in con.execute('SELECT * FROM "'+name+'" ORDER BY rowid')]
   for row in rows:
    field='user_id' if name=='requests' else 'owner' if name in ['releases','reports'] else None
    if field and row[field] in mapping:row[field]=mapping[row[field]]
   batches=[rows[i:i+100] for i in range(0,len(rows),100)]
   tables.append({'name':name,'columns':cols,'rows':len(rows),'hashes':[hashlib.sha256(json.dumps(b,ensure_ascii=False,separators=(',',':')).encode()).hexdigest() for b in batches]});payload.append({'name':name,'batches':batches})
  con.close()
  obs=[];objpayload=[]
  if label=='reporting':
   objmeta=json.loads(Path(objects,'objects-manifest.json').read_text())
   for item in objmeta['objects']:
    b=Path(objects,item['key']).read_bytes();assert hashlib.sha256(b).hexdigest()==item['sha256'];obs.append(item);objpayload.append({'key':item['key'],'base64':base64.b64encode(b).decode()})
  manifest={'dataset':hashlib.sha256(json.dumps(tables,sort_keys=True).encode()).hexdigest(),'tables':tables,'objects':obs}
  (out/(label+'-restore-payload.json')).write_text(json.dumps({'dataset':manifest['dataset'],'tables':payload,'objects':objpayload},ensure_ascii=False,separators=(',',':')))
  migrations=dst/'drizzle';number=max(int(x.name.split('_')[0]) for x in migrations.glob('*.sql'))+1
  (migrations/(f'{number:04d}_restore_receipts.sql')).write_text('CREATE TABLE restore_batches (dataset TEXT NOT NULL, table_name TEXT NOT NULL, batch INTEGER NOT NULL, sha TEXT NOT NULL, PRIMARY KEY(dataset,table_name,batch));\n')
  if label=='reporting':
   shutil.copy2(ROOT/'tools/team_handover/restore_runtime.mjs',dst/'lib/restore-runtime.mjs');(dst/'lib/restore-manifest.json').write_text(json.dumps(manifest))
   route=dst/'app/api/restore';route.mkdir(parents=True)
   (dst/'host-env.d.ts').write_text('declare namespace Cloudflare { interface Env { RESTORE_ADMIN_EMAIL: string; } }\n')
   (route/'route.ts').write_text("import {env} from 'cloudflare:workers';\nimport {identity} from '../../../lib/service';\nimport {restoreRequest,restoreHTML} from '../../../lib/restore-runtime.mjs';\nimport manifest from '../../../lib/restore-manifest.json';\nexport async function GET(req:Request){const u=await identity();if(!env.RESTORE_ADMIN_EMAIL||u.email?.toLowerCase()!==env.RESTORE_ADMIN_EMAIL.toLowerCase())return new Response('Access denied',{status:403});return new Response(restoreHTML('/api/restore'),{headers:{'Content-Type':'text/html','Cache-Control':'private,no-store'}})}\nexport async function POST(req:Request){const u=await identity();return restoreRequest(req,env,manifest,u.email||'')}\n")
   # Preview must not report a ready release while only metadata has restored.
   p=dst/'lib/service.ts';s=p.read_text();needle="if(release?.status!=='ready')throw Error('Dataset import and release validation are not complete');";s=s.replace(needle,needle+"const restored=await db().prepare('SELECT count(*) n FROM observations WHERE release=?').bind(RELEASE).first<{n:number}>();if(restored?.n!==release.expected)throw Error('Dataset restore is incomplete');");p.write_text(s)
  else:
   p=dst/'worker/index.js';s=p.read_text();s="import {restoreRequest,restoreHTML} from './restore-runtime.mjs';\nconst restoreManifest="+json.dumps(manifest)+";\n"+s
   needle="if(path.startsWith('/api/admin/')&&!admin)return j({error:'This control is limited to the connected agent account.'},403);"
   assert needle in s
   s=s.replace(needle,needle+"\n if(path==='/admin/restore'){if(!admin)return j({error:'Access denied'},403);return new Response(restoreHTML('/api/admin/restore'),{headers:{'Content-Type':'text/html','Cache-Control':'private,no-store'}})}\n if(path==='/api/admin/restore')return restoreRequest(req,env,restoreManifest,email);\n")
   p.write_text(s);shutil.copy2(ROOT/'tools/team_handover/restore_runtime.mjs',dst/'worker/restore-runtime.mjs')
   p=dst/'scripts/build.sh';s=p.read_text()+ '\ncp "$project_root/worker/restore-runtime.mjs" "$dist_root/server/restore-runtime.mjs"\n';p.write_text(s)
  # Old authoring IDs must not survive as an accidental deployment target.
  for p in dst.rglob('*'):
   if p.is_file() and p.suffix in ['.json','.js','.mjs','.ts','.tsx','.md','.py']:
    s=p.read_text(errors='strict');s=s.replace(OLD[label],config[label+'_project_id'])
    for old,new in [('https://kidde-dashboard-support.truepoint-co-5031.chatgpt.site',config['support_site_url']),('https://kidde-intelligence-reporting.truepoint-co-5031.chatgpt.site',config['reporting_site_url']),('https://app.powerbi.com/groups/me/reports/b4918716-5cb3-4644-bacd-a541bd3f8935/55df9ec20035a054cd3d?experience=power-bi',config['dashboard_url']),('https://truepointagency.sharepoint.com/:w:/r/sites/TruePointDocuments/_layouts/15/Doc.aspx?sourcedoc=%7BBBDBE7A3-F7B5-4E71-98BC-C59CE1C55297%7D&action=default',config['manual_url'])]:s=s.replace(old,new)
    if not config.get('reporting_plugin_url'):
     s=re.sub(r'<p><a href="https://chatgpt.com/plugins/plugin_asdk_app_sites_[^"]+"[^>]*>Open Kidde Intelligence Reporting in ChatGPT[^<]*</a></p>','<p>Connect this new Site’s private reporting plugin after publication; see the new-host guide.</p>',s)
    else:s=re.sub(r'https://chatgpt.com/plugins/plugin_asdk_app_sites_[a-zA-Z0-9]+',config['reporting_plugin_url'],s)
    p.write_text(s)
  if label=='support':
   p=dst/'worker/index.js';s=p.read_text();s=s.replace("'kidde-dashboard-support.truepoint-co-5031.chatgpt.site'",','.join(repr(h) for h in dict.fromkeys([urlparse(config['support_site_url']).hostname,urlparse(config['reporting_site_url']).hostname])));p.write_text(s)
   p=dst/'bridge/support.example.json';j=json.loads(p.read_text());j['site']=config['support_site_url'];p.write_text(json.dumps(j,indent=2)+'\n')
 (out/'RUNTIME_SETUP.json').write_text(json.dumps({'set_environment_names_only':['RESTORE_ADMIN_EMAIL','SUPPORT_ADMIN_EMAIL'],'restore_admin_email':email,'support_site_url':config['support_site_url'],'reporting_site_url':config['reporting_site_url'],'paid_collection_paused':True,'amazon_paused':True,'automatic_deploy':False,'new_accounts_required':True,'identity_mapping':config.get('verified_identity_map',{}),'runner_automatically_started':False},indent=2)+'\n')
 return {'prepared':True,'output':str(out),'live_deployed':False,'paid_collection_paused':True,'amazon_paused':True}

def main():
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('--config',type=Path,required=True);p.add_argument('--core',type=Path,required=True);p.add_argument('--report-objects',type=Path,required=True);p.add_argument('--output',type=Path,required=True);a=p.parse_args();print(json.dumps(prepare(json.loads(a.config.read_text()),a.core,a.report_objects,a.output)))
if __name__=='__main__':main()
