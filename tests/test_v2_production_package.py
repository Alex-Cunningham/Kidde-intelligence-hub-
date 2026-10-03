import csv,json,tempfile,unittest
from pathlib import Path
from scripts.build_v2_production_package import eligibility,verified_rows,sha
class ProductionPackageTests(unittest.TestCase):
 def native(self):return dict(source_name='Bazaarvoice Native',destination_instance='kidde_native',external_review_id='1',review_key='a',source_product_key='p',rating='5',review_date='',review_submitted_at='',review_published_at='',model_id='',generation='')
 def test_candidate_and_destination_grains_never_add_to_canonical(self):
  r=eligibility([self.native()],[{'review_key':'b','rating':'1'}]);self.assertEqual(r['primary_native_source_candidates'],1);self.assertEqual(r['network_destination_observations_local'],1);self.assertIsNone(r['global_unique_canonical_review_count']);self.assertEqual(r['new_approved_canonical_review_rows'],0);self.assertEqual(r['network_destination_rows_authorized_for_azure'],0)
 def test_relabelled_native_identity_and_fractional_rating_rejected(self):
  n=self.native();other={**n,'review_key':'different'}
  with self.assertRaises(ValueError):eligibility([n,other],[])
  with self.assertRaises(ValueError):eligibility([{**n,'rating':'4.5'}],[])
  with self.assertRaises(ValueError):eligibility([n],[{'review_key':'b','rating':'4.5'}])
 def test_dates_and_model_values_remain_quarantined(self):
  for field in ('review_date','review_submitted_at','review_published_at','model_id','generation'):
   with self.subTest(field=field),self.assertRaises(ValueError):eligibility([{**self.native(),field:'unsupported'}],[])
 def test_existing_runner_approval_contracts_remain_false_by_default(self):
  from types import SimpleNamespace
  from scripts.deploy_v2_identity_serving_migrations import migration_packet,approved
  from scripts.deploy_native_v2_candidates import require_write_approval
  settings=SimpleNamespace(allow_azure_sql_writes=True,azure_sql_server='target',azure_sql_database='database');m=migration_packet();common=dict(approved=False,approved_by=None,server='target',database='database');migration={**common,'action':m['action'],'migrations':m['migrations'],'expected_baseline':m['expected_baseline']}
  with self.assertRaises(ValueError):approved(settings,migration,m)
  approved(settings,{**migration,'approved':True,'approved_by':'test-only'},m)
  plan={'batch_sha256':'a'*64,'migration_sha256':{'011.sql':'b'*64},'expected_baseline':{'reviews':765}} ;candidate={**common,'action':'stage_native_v2_candidates',**plan}
  with self.assertRaises(ValueError):require_write_approval(settings,candidate,plan)
  require_write_approval(settings,{**candidate,'approved':True,'approved_by':'test-only'},plan)
  with self.assertRaises(ValueError):require_write_approval(settings,{**candidate,'approved':True,'approved_by':'test-only','database':'wrong'},plan)
 def test_serving_view_names_preserve_numeric_identifiers(self):
  import re
  root=Path(__file__).resolve().parents[1]
  expected={'vw_v2_review_explorer','vw_v2_review_performance','vw_v2_rating_distribution','vw_v2_review_trend','vw_v2_product_model_hierarchy','vw_v2_retailer_sku_hierarchy','vw_v2_generation_comparison','vw_v2_competitive_comparison'}
  for name in ('scripts/build_v2_production_package.py','scripts/deploy_v2_identity_serving_migrations.py'):
   source=(root/name).read_text();match=re.search(r"re.findall\(r'([^']*CREATE OR ALTER VIEW[^']*)'",source);self.assertIsNotNone(match);names=re.findall(match.group(1),(root/'sql/012_v2_rating_first_serving.sql').read_text());self.assertEqual(set(names),expected);self.assertEqual(len(names),8)
 def test_bundle_tamper_and_unsafe_filename_failclosed(self):
  with tempfile.TemporaryDirectory() as tmp:
   p=Path(tmp);f=p/'ReviewExplorer.csv'
   with f.open('w',encoding='utf-8-sig',newline='') as h:
    w=csv.DictWriter(h,fieldnames=list(self.native()));w.writeheader();w.writerow(self.native())
   (p/'manifest.json').write_text(json.dumps({'files_sha256':{f.name:sha(f)}}));self.assertEqual(len(verified_rows(p)[1]),1)
   f.write_text('tampered')
   with self.assertRaises(ValueError):verified_rows(p)
   (p/'manifest.json').write_text(json.dumps({'files_sha256':{'../ReviewExplorer.csv':'x'}}))
   with self.assertRaises(ValueError):verified_rows(p)
 def test_v6_release_hashes_and_zero_reuse_inventory(self):
  root=Path(__file__).resolve().parents[1];package=root/'exports/v2_production_package_2026-10-03_v6'
  if not package.is_dir():self.skipTest('local v6 review package unavailable')
  hashes=json.loads((package/'package_files_sha256.json').read_text())
  self.assertEqual(len(hashes),5)
  for name,expected in hashes.items():self.assertEqual(sha(package/name),expected)
  release=json.loads((package/'release.json').read_text())
  self.assertEqual(len(release['artifacts_sha256']),10)
  for name,expected in release['artifacts_sha256'].items():self.assertEqual(sha(root/name),expected)
  self.assertEqual(len(set(release['serving_views'])),8)
  self.assertEqual((release['expected_create_reuse']['migration011']['reuse_tables'],release['expected_create_reuse']['migration012']['replace_existing_views']),(0,0))
  self.assertEqual(release['status'],'HUMAN_REQUIRED')
  self.assertFalse(json.loads((package/'migration_approval_TEMPLATE.json').read_text())['approved'])
  self.assertFalse(json.loads((package/'candidate_approval_TEMPLATE.json').read_text())['approved'])
if __name__=='__main__':unittest.main()
