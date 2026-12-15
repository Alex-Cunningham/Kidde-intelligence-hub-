import hashlib,importlib.util,json,shutil,sqlite3,subprocess,tempfile,unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3]
s=importlib.util.spec_from_file_location('prepare',ROOT/'tools/team_handover/prepare_new_host.py');p=importlib.util.module_from_spec(s);s.loader.exec_module(p)
def config():
 return dict(github_repository='fixture-owner/private-copy',reporting_project_id='appgprj_aabbcc',support_project_id='appgprj_ddeeff',restore_admin_email='new-host@truepointagency.com',dashboard_url='https://app.powerbi.com/groups/fixture/reports/new',manual_url='https://example.com/manual',reporting_site_url='https://reporting-fixture.chatgpt.site',support_site_url='https://support-fixture.chatgpt.site')
class NewHostTests(unittest.TestCase):
 def test_refuses_original_targets_before_copy(self):
  for field,value in [('github_repository','Alex-Cunningham/Kidde-intelligence-hub-'),('reporting_project_id',p.OLD['reporting']),('support_site_url','https://kidde-dashboard-support.truepoint-co-5031.chatgpt.site'),('dashboard_url','https://app.powerbi.com/groups/me/reports/b4918716-5cb3-4644-bacd-a541bd3f8935')]:
   with self.subTest(field=field),tempfile.TemporaryDirectory() as tmp:
    c=config();c[field]=value
    with self.assertRaises(ValueError):p.prepare(c,'absent','absent',Path(tmp)/'out')
    self.assertFalse((Path(tmp)/'out').exists())
 @unittest.skipUnless(shutil.which('node'),'Node required')
 def test_synthetic_new_host_restore_and_access_boundaries(self):
  major=int(subprocess.check_output(['node','-p','process.versions.node.split(".")[0]'],text=True))
  if major<24:self.skipTest('Node 24 needed for isolated SQLite rehearsal')
  with tempfile.TemporaryDirectory() as tmp:
   root=Path(tmp);core=root/'core';core.mkdir();objects=root/'objects';objects.mkdir();out=root/'prepared'
   for label in ['reporting','support']:
    db=sqlite3.connect(core/(label+'-hosted.sqlite3'))
    for sql in sorted((ROOT/f'tools/{label}_service/drizzle').glob('*.sql')):db.executescript(sql.read_text())
    names=['releases','observations','import_batches','reports'] if label=='reporting' else ['requests','events','webhook_deliveries']
    for name in names:
     cols=list(db.execute('PRAGMA table_info("'+name+'")'))
     for i in range(151 if name=='observations' else 1):
      row={c[1]:i if c[2].upper()=='INTEGER' else 'fixture-'+str(i) for c in cols}
      db.execute('INSERT INTO "'+name+'"('+','.join('"'+c+'"' for c in row)+') VALUES('+','.join('?' for _ in row)+')',list(row.values()))
    db.commit();db.close()
   b=b'%PDF-fixture';(objects/'fixture.pdf').write_bytes(b);(objects/'objects-manifest.json').write_text(json.dumps({'objects':[{'key':'fixture.pdf','bytes':len(b),'sha256':hashlib.sha256(b).hexdigest()}]}))
   p.prepare(config(),core,objects,out)
   worker=(out/'support-site/worker/index.js').read_text();self.assertNotIn('kidde-dashboard-support.truepoint-co-5031.chatgpt.site',worker);self.assertNotIn('b4918716-5cb3-4644-bacd-a541bd3f8935',worker)
   ui=(out/'reporting-site/components/report-builder.tsx').read_text();self.assertNotIn('plugin_asdk_app_sites_',ui);self.assertIn(config()['manual_url'],ui)
   result=subprocess.run(['node',str(ROOT/'tools/team_handover/rehearse_restore.mjs'),str(out)],capture_output=True,text=True)
   self.assertEqual(result.returncode,0,result.stderr[-2000:]);self.assertIn('"replay_verified":true',result.stdout);self.assertIn('"configured_site_result_links_verified":true',result.stdout)
   self.assertFalse(json.loads((out/'RUNTIME_SETUP.json').read_text())['runner_automatically_started'])
   for args in [['bash','scripts/build.sh'],['node','scripts/validate-artifact.mjs']]:
    built=subprocess.run(args,cwd=out/'support-site',capture_output=True,text=True)
    self.assertEqual(built.returncode,0,built.stdout[-1000:]+built.stderr[-2000:])
   (out/'support-site/dist/server/restore-runtime.mjs').unlink()
   missing=subprocess.run(['node','scripts/validate-artifact.mjs'],cwd=out/'support-site',capture_output=True,text=True)
   self.assertNotEqual(missing.returncode,0);self.assertIn('ERR_MODULE_NOT_FOUND',missing.stderr)
   with self.assertRaises(FileExistsError):p.prepare(config(),core,objects,out)
if __name__=='__main__':unittest.main()
