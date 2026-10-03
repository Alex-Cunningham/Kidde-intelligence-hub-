import json,tempfile,unittest
from pathlib import Path
from src.processing.bazaarvoice_staging.ui_stage import stage_ui,parse_page,verify_ui,FILTER_LABEL,filter_metadata
from src.processing.bazaarvoice_staging.ui_archive import inspect_archive,seal_archive,ARCHIVE_KIND,PRODUCT_KIND
from src.processing.bazaarvoice_staging.ui_products import parse_products
from src.processing.bazaarvoice_staging.stage import sha256
class ArchiveTests(unittest.TestCase):
 def setUp(self):
  self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name)
  self.primary=self.page('primary.json',1,1,900,False);stage_ui([self.primary],output_root=self.root/'base',run_id='primary');self.base=self.root/'base/primary'
  self.one=self.page('page-0001.json',1,26,1,True);self.two=self.page('page-0002.json',2,26,26,True)
 def tearDown(self):self.temp.cleanup()
 def page(self,name,number,total,startid,archive):
  first=(number-1)*25+1;last=min(first+24,total);cards=[]
  for i in range(last-first+1):
   rid=str(startid+i);day='January 1, 2001' if archive else 'January 1, 2024';text=f'Title\nFull text\nPosted by Source on {day}\nReview ID: {rid}\nApproved\nLast moderated\n\nJanuary 2, 2024\n\nModeration details\nReview details'
   cards.append({'visible_text':text,'title':'Title','review_text':'Full text','rating_labels':['5 / 5'],'product_buttons':['Product'],'links':[{'text':'Review details','href':f'/ratingsandreviews/review/{rid}?client=Kidde&isNative=true'}]})
  p=self.root/name;p.write_text(json.dumps({'schema_version':1,'source_kind':ARCHIVE_KIND if archive else 'bazaarvoice_native_ui','source_url':f'https://portal.bazaarvoice.com/ratingsandreviews/reviews/{number}','observed_at_utc':'2026-10-03T15:00:00Z','requested_start':'2000-01-01' if archive else '2024-01-01','requested_end':'2023-12-31' if archive else '2026-10-03','filter_basis_visible':FILTER_LABEL,'pagination':f'{first} - {last} of {total} Reviews','snapshot':'\n'.join(c['visible_text'] for c in cards),'cards':cards}));return p
 def test_reverse_partial_resume_inspect_then_complete_immutable_seal(self):
  before=sha256(self.two);partial=inspect_archive([self.two],self.base,expected_total=26);self.assertEqual(partial['missing_pages'],[1]);self.assertFalse(partial['declared_ui_population_fully_captured'])
  with self.assertRaises(ValueError):seal_archive([self.two],self.base,output_root=self.root/'archive',run_id='one',expected_total=26)
  self.assertFalse((self.root/'archive/one').exists())
  full=seal_archive([self.two,self.one],self.base,output_root=self.root/'archive',run_id='one',expected_total=26);self.assertEqual(full['captured_distinct_source_ids'],26);self.assertEqual(full['primary_archive_source_id_overlap'],0);self.assertTrue(verify_ui(self.root/'archive/one'));self.assertEqual(sha256(self.two),before)
  with self.assertRaises(FileExistsError):seal_archive([self.one,self.two],self.base,output_root=self.root/'archive',run_id='one',expected_total=26)
 def test_auxiliary_panel_snapshot_alias_is_hash_bound_and_conflicts_rejected(self):
  p=self.root/'filter.json';snapshot='\n'.join(['spinbutton "month": "1"','spinbutton "day": "1"','spinbutton "year": "2000"','spinbutton "month": "12"','spinbutton "day": "31"','spinbutton "year": "2023"',FILTER_LABEL]);value={'schema_version':1,'source_url':'https://portal.bazaarvoice.com/ratingsandreviews/reviews','observed_at_utc':'2026-10-03T15:00:00Z','panel_snapshot':snapshot};p.write_text(json.dumps(value));self.assertEqual(filter_metadata(p,'2000-01-01','2023-12-31')['sha256'],sha256(p));value['snapshot']='conflicting';p.write_text(json.dumps(value))
  with self.assertRaises(ValueError):filter_metadata(p,'2000-01-01','2023-12-31')
 def test_archive_kind_must_be_explicit_and_primary_scope_unchanged(self):
  with self.assertRaises(ValueError):parse_page(self.one)
  with self.assertRaises(ValueError):parse_page(self.primary,source_kind=ARCHIVE_KIND)
  self.assertTrue(verify_ui(self.base))
 def test_scope_identity_and_page_duplication_rejected(self):
  original=self.one.read_text();value=json.loads(original);value['requested_end']='2024-01-01';self.one.write_text(json.dumps(value))
  with self.assertRaises(ValueError):inspect_archive([self.one],self.base,expected_total=26)
  self.one.write_text(original)
  with self.assertRaises(ValueError):inspect_archive([self.one,self.one],self.base,expected_total=26)
  overlap=self.page('overlap.json',1,26,900,True)
  with self.assertRaises(ValueError):inspect_archive([overlap],self.base,expected_total=26)
 def test_archive_product_dialog_preserves_raw_hash_and_source_scope(self):
  metadata,rows=parse_page(self.two,source_kind=ARCHIVE_KIND);p=self.root/'products.json';p.write_text(json.dumps({'schema_version':1,'source_kind':PRODUCT_KIND,'page_number':2,'source_page_sha256':sha256(self.two),'requested_start':'2000-01-01','requested_end':'2023-12-31','observed_at_utc':'2026-10-03T15:00:00Z','source_url':'https://portal.bazaarvoice.com/ratingsandreviews/reviews/2','pagination':'26 - 26 of 26 Reviews','observations':[{'review_id':'26','card_ordinal':1,'product_button_label':'Product','dialog_text':'Product ID: source1','rows':[['Product ID:','source1']],'links':[]}]}))
  with self.assertRaises(ValueError):parse_products(p,{2:metadata},{2:rows})
  _,records=parse_products(p,{2:metadata},{2:rows},source_kind=PRODUCT_KIND);self.assertEqual(records[0]['source_product_id'],'source1');self.assertIsNone(records[0]['v2_model_id'])
if __name__=='__main__':unittest.main()
