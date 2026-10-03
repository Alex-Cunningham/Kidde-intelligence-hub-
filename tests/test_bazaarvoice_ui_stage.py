import json
import csv
from scripts.stage_bazaarvoice_ui import safe_summary
from src.processing.bazaarvoice_staging.stage import stage as stage_csv
import tempfile
import unittest
from datetime import date
from pathlib import Path
from src.processing.bazaarvoice_staging.ui_stage import parse_page,stage_ui,serve_ui,verify_ui,FILTER_LABEL

class UIStageTests(unittest.TestCase):
    def setUp(self):self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name)
    def tearDown(self):self.temp.cleanup()
    def page(self,number=1,total=50):
        first=(number-1)*25+1;last=min(first+24,total);cards=[]
        for rid in range(first,last+1):
            cards.append({'links':[{'href':f'/ratingsandreviews/review/{rid}?client=Kidde&isNative=true','text':'Review details'}],
                          'rating_labels':['5 / 5'],'review_text':'Synthetic body','title':'Synthetic title','product_buttons':['Visible label only'],
                          'visible_text':f'Synthetic body\nPosted by Synthetic on January 23, 2024\nReview ID: {rid}'})
        value={'schema_version':1,'source_kind':'bazaarvoice_native_ui','source_url':f'https://portal.bazaarvoice.com/ratingsandreviews/reviews/{number}',
               'observed_at_utc':'2026-10-03T05:34:23Z','requested_start':'2024-01-01','requested_end':'2026-10-03','filter_basis_visible':FILTER_LABEL,
               'pagination':f'{first} - {last} of {total} Reviews','cards':cards,'snapshot':'\n'.join(c['visible_text'] for c in cards)}
        path=self.root/f'page-{number:04d}.json';path.write_text(json.dumps(value));return path
    def alter(self,path,mutate):
        value=json.loads(path.read_text());mutate(value);path.write_text(json.dumps(value))
    def test_separate_sealed_corpus_and_explicit_date_basis(self):
        p=self.page();result=stage_ui([p],output_root=self.root/'runs',run_id='one')
        self.assertEqual(result['captured_distinct_ids'],25);self.assertFalse(result['declared_ui_population_fully_captured'])
        run=self.root/'runs'/'one';self.assertTrue(verify_ui(run))
        with self.assertRaises(ValueError):serve_ui(run,start=date(2024,1,1))
        served=serve_ui(run,start=date(2024,1,1),date_basis='ui_displayed_posted_date')
        self.assertEqual(served['observed_volume'],25)
        self.assertIsNone(served['rows'][0]['review_submitted_at']);self.assertIsNone(served['rows'][0]['source_product_id'])
        self.assertEqual(result['analytical_submission_date_quarantined'],25)
        with self.assertRaises(FileExistsError):stage_ui([p],output_root=self.root/'runs',run_id='one')
    def test_complete_declared_population_never_client_complete(self):
        result=stage_ui([self.page(2,27),self.page(1,27)],output_root=self.root/'runs',run_id='complete')
        self.assertEqual(result['captured_distinct_ids'],27);self.assertTrue(result['declared_ui_population_fully_captured'])
        self.assertFalse(result['client_or_historical_completeness_proven'])
    def test_missing_duplicate_pages_and_shifted_totals_rejected(self):
        p1=self.page(1,75);p3=self.page(3,75)
        with self.assertRaises(ValueError):stage_ui([p1,p3],output_root=self.root/'runs',run_id='gap')
        with self.assertRaises(ValueError):stage_ui([p1,p1],output_root=self.root/'runs',run_id='repeat')
        p2=self.page(2,50)
        with self.assertRaises(ValueError):stage_ui([p1,p2],output_root=self.root/'runs',run_id='changedtotal')
    def test_bad_id_rating_date_text_and_cardcount_rejected(self):
        mutations=[lambda d:d['cards'][0].update(rating_labels=['4.5 / 5']),
                   lambda d:d['cards'][0].update(visible_text=d['cards'][0]['visible_text'].replace('January 23','February 30')),
                   lambda d:d['cards'][0].update(review_text='Not visible'),
                   lambda d:d['cards'][0]['links'][0].update(href='/ratingsandreviews/review/999?client=Kidde&isNative=true'),
                   lambda d:d.update(snapshot=d['snapshot']+'\n- button "Show more"'),
                   lambda d:d.update(source_url='https://portal.bazaarvoice.com/ratingsandreviews/reviews/2'),
                   lambda d:d['cards'].pop()]
        for mutate in mutations:
            with self.subTest(mutate=mutate):
                p=self.page();self.alter(p,mutate)
                with self.assertRaises(ValueError):parse_page(p)
    def test_crosspage_duplicate_identity_rejected(self):
        p1=self.page();p2=self.page(2)
        def dup(d):
            c=d['cards'][0];c['visible_text']=c['visible_text'].replace('Review ID: 26','Review ID: 1');c['links'][0]['href']=c['links'][0]['href'].replace('/26?','/1?');d['snapshot']+='\nReview ID: 1'
        self.alter(p2,dup)
        with self.assertRaises(ValueError):stage_ui([p1,p2],output_root=self.root/'runs',run_id='duplicate')
    def test_missing_text_and_title_preserved_but_snapshot_id_mismatch_rejected(self):
        p=self.page()
        self.alter(p,lambda d:d['cards'][0].update(review_text=None,title=None))
        result=stage_ui([p],output_root=self.root/'runs',run_id='missingtext')
        self.assertEqual(result['text_absent_rows'],1)
        row=serve_ui(self.root/'runs/missingtext',review_id='1')['rows'][0]
        self.assertIsNone(row['review_text']);self.assertIsNone(row['title'])
        for replacement in ('Review ID: 2','Review ID: 999'):
            p=self.page()
            self.alter(p,lambda d:d.update(snapshot=d['snapshot'].replace('Review ID: 1\n',replacement+'\n',1)))
            with self.assertRaises(ValueError):parse_page(p)

    def test_csv_overlap_retains_date_disagreement_without_merge(self):
        catalog=self.root/'catalog.csv';catalog.write_text('Product ID\np\n')
        source=self.root/'native.csv'
        row={'Review ID':'1','Product ID':'p','Review Submission Date':'2024-01-24 03:00:00','Review First Moderated Date':'2024-01-25','Overall Rating':'5'}
        with source.open('w',newline='') as f:
            writer=csv.DictWriter(f,fieldnames=list(row));writer.writeheader();writer.writerow(row)
        stage_csv(native_paths=[source],network_paths=[],catalog_path=catalog,output_root=self.root/'csv',run_id='native')
        result=stage_ui([self.page()],output_root=self.root/'runs',run_id='overlap',csv_runs=[self.root/'csv/native'])
        self.assertEqual(result['overlap']['counts']['overlap_distinct_ids'],1)
        self.assertEqual(result['overlap']['counts']['rating_matches'],1)
        self.assertEqual(result['overlap']['counts']['displayed_vs_submission_date_mismatches'],1)
        self.assertFalse(result['overlap']['corpora_merged'])
        self.assertEqual(result['captured_distinct_ids'],25)

    def test_auxiliary_filter_configuration_bound_without_date_equivalence(self):
        path=self.root/'filter.json'
        snapshot='\n'.join(f'- spinbutton "{key}": "{value}"' for key,value in [('month',1),('day',1),('year',2024),('month',10),('day',3),('year',2026)])+'\n'+FILTER_LABEL
        value={'schema_version':1,'source_url':'https://portal.bazaarvoice.com/ratingsandreviews/reviews/79','observed_at_utc':'2026-10-03T05:50:59Z','snapshot':snapshot}
        path.write_text(json.dumps(value))
        result=stage_ui([self.page()],output_root=self.root/'runs',run_id='filter',filter_evidence=path)
        self.assertEqual(result['captured_pages'],1)
        self.assertEqual(result['filter_configuration_evidence']['requested_start'],'2024-01-01')
        self.assertFalse(result['filter_configuration_evidence']['ui_posted_submission_equivalence_approved'])
        run=self.root/'runs/filter';copied=run/'auxiliary/filter-evidence.json';copied.chmod(0o644);copied.write_text('tampered')
        self.assertFalse(verify_ui(run))
        value['snapshot']=snapshot.replace('"2024"','"2023"');path.write_text(json.dumps(value))
        with self.assertRaises(ValueError):stage_ui([self.page()],output_root=self.root/'runs',run_id='wrong',filter_evidence=path)

    def test_safe_summary_excludes_row_level_date_values_without_mutating_seal(self):
        local={'captured_distinct_ids':25,'overlap':{'counts':{'displayed_vs_submission_date_mismatches':2},'date_mismatch_values_without_ids':[{'csv_submission_raw':'2026-08-30 03:28:42'}]}}
        safe=safe_summary(local)
        self.assertNotIn('date_mismatch_values_without_ids',safe['overlap'])
        self.assertNotIn('03:28:42',json.dumps(safe))
        self.assertIn('date_mismatch_values_without_ids',local['overlap'])
        self.assertEqual(safe['overlap']['counts']['displayed_vs_submission_date_mismatches'],2)

    def test_tampering_blocks_serving(self):
        stage_ui([self.page()],output_root=self.root/'runs',run_id='tamper');run=self.root/'runs/tamper'
        (run/'staged_ui.jsonl').write_text('tampered')
        self.assertFalse(verify_ui(run))
        with self.assertRaises(ValueError):serve_ui(run)

if __name__=='__main__':unittest.main()
