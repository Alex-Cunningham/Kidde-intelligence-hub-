import json
import tempfile
import unittest
from datetime import date
from pathlib import Path
from src.processing.bazaarvoice_staging.ui_stage import stage_ui,FILTER_LABEL
from src.processing.bazaarvoice_staging.stage import sha256
from src.processing.bazaarvoice_staging.ui_products import stage_products,query_products,monthly_products,compare_periods,drillthrough_product,verify_products,moderation_from_card,safe_aggregate

class ProductEnrichmentTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name)
        cards=[]
        for index,(rating,day,status) in enumerate([(1,'January 23, 2024','Approved'),(4,'September 1, 2024','Rejected'),(5,'September 2, 2024','Approved')],1):
            footer=f'{status}\nLast moderated\n\nOctober 1, 2026\n\nModeration details\nReview details'
            visible=f'Approved is a word in this synthetic body\nPosted by Synthetic on {day}\nReview ID: {index}\n{footer}'
            cards.append({'review_text':'Approved is a word in this synthetic body','title':'Synthetic title','visible_text':visible,'product_buttons':['Visible label'],
                          'rating_labels':[f'{rating} / 5'],'links':[{'text':'Review details','href':f'/ratingsandreviews/review/{index}?client=Kidde&isNative=true'}]})
        value={'schema_version':1,'source_kind':'bazaarvoice_native_ui','source_url':'https://portal.bazaarvoice.com/ratingsandreviews/reviews',
               'observed_at_utc':'2026-10-03T05:34:23Z','requested_start':'2024-01-01','requested_end':'2026-10-03','filter_basis_visible':FILTER_LABEL,
               'pagination':'1 - 3 of 3 Reviews','snapshot':'\n'.join(c['visible_text'] for c in cards),'cards':cards}
        self.page=self.root/'page-0001.json';self.page.write_text(json.dumps(value))
        stage_ui([self.page],output_root=self.root/'ui',run_id='base');self.base=self.root/'ui/base'
        self.catalog=self.root/'catalog.csv';self.catalog.write_text('Product ID,Product Name,Brand,Category,Model Number\np1,Descriptive one,Kidde,Smoke,model-unapproved\np2,Descriptive two,Kidde,Smoke,model-unapproved\np3,Descriptive three,Kidde,Smoke,model-unapproved\n')
        observations=[]
        for i in range(1,4):
            rows=[['Product ID:',f'p{i}'],['Brand:','Kidde'],['Category:','Smoke'],['Category ID:','smoke']]
            observations.append({'review_id':str(i),'card_ordinal':i,'product_button_label':'Visible label','rows':rows,'dialog_text':'\n'.join(label+'\t'+value for label,value in rows),'links':[]})
        self.product=self.root/'product-page-0001.json'
        self.product.write_text(json.dumps({'schema_version':1,'source_kind':'bazaarvoice_native_ui_product_dialogs','page_number':1,'source_page_sha256':sha256(self.page),'requested_start':'2024-01-01','requested_end':'2026-10-03','observed_at_utc':'2026-10-03T06:00:00Z','source_url':'https://portal.bazaarvoice.com/ratingsandreviews/reviews','pagination':'1 - 3 of 3 Reviews','observations':observations}))
    def tearDown(self):self.temp.cleanup()
    def alter(self,change):
        value=json.loads(self.product.read_text());change(value);self.product.write_text(json.dumps(value))
    def build(self):
        summary=stage_products([self.product],ui_run=self.base,output_root=self.root/'enriched',run_id='one',catalog_path=self.catalog)
        return self.root/'enriched/one',summary
    def test_exact_source_product_catalog_binding_never_v2_and_status_scope(self):
        run,summary=self.build();self.assertTrue(verify_products(run,self.base))
        self.assertEqual(summary['catalog_binding_counts'],{'EXACT_SOURCE_CATALOG_ID':3})
        detail=drillthrough_product(run,self.base,'2');row=detail['review']
        self.assertEqual(row['product_mapping_status'],'source_id_bound_v2_mapping_unapproved')
        self.assertEqual(row['source_product_id'],'p2');self.assertEqual(row['source_moderation_status'],'Rejected')
        self.assertIsNone(row['review_submitted_at']);self.assertIsNone(row['product_enrichment']['v2_model_id'])
        self.assertEqual(detail['raw_product_observation']['review_id'],'2')
        self.assertEqual(query_products(run,self.base,filters={'source_moderation_status':'Approved'})['average_rating'],'3')
        self.assertEqual(query_products(run,self.base,filters={'source_product_id':'p2'})['average_rating'],'4')
    def test_rating_math_shares_and_safe_export(self):
        run,_=self.build();m=query_products(run,self.base)
        self.assertEqual(m['observed_review_volume'],3);self.assertEqual(sum(m['star_counts'].values()),3)
        self.assertEqual(m['average_rating'],'3.333333333333333333333333333')
        self.assertEqual(m['one_two_star_percentage'],'33.33333333333333333333333333')
        self.assertEqual(m['four_five_star_percentage'],'66.66666666666666666666666667')
        self.assertNotIn('review_ids',safe_aggregate(m));self.assertEqual(m['source_moderation_counts'],{'Approved':2,'Rejected':1})
    def test_34_months_null_gaps_period_boundary_and_invalid_dimensions(self):
        run,_=self.build();monthly=monthly_products(run,self.base,start=date(2024,1,1),end_exclusive=date(2026,10,4))
        self.assertEqual(len(monthly),34);self.assertIsNone(monthly[1]['observed_review_volume'])
        split=compare_periods(run,self.base,periods=[(date(2024,1,1),date(2024,9,1)),(date(2024,9,1),date(2026,10,4))])
        self.assertEqual([p['observed_review_volume'] for p in split['periods']],[1,2])
        self.assertEqual(split['interpretation'],'descriptive_only_no_causality')
        with self.assertRaises(ValueError):query_products(run,self.base,start=date(2024,1,1))
        with self.assertRaises(ValueError):query_products(run,self.base,filters={'generation':'new'})
    def test_wrong_review_id_page_and_hash_rejected(self):
        original=self.product.read_text()
        for change in (lambda d:d['observations'][0].update(review_id='99'),lambda d:d.update(page_number=2),lambda d:d.update(source_page_sha256='bad'),lambda d:d['observations'][0].update(card_ordinal=2)):
            self.product.write_text(original);self.alter(change)
            with self.assertRaises(ValueError):self.build()
    def test_missing_recaptured_pagination_preserved_as_explicit_gap(self):
        self.alter(lambda d:d.pop('pagination'));run,summary=self.build()
        self.assertEqual(summary['product_capture_pagination_status_counts'],{'not_recorded_original_page_hash_bound':1})
        self.assertTrue(verify_products(run,self.base))
    def test_wrong_pagination_range_or_total_rejected(self):
        original=self.product.read_text()
        for pagination in ('1 - 3 of 4 Reviews','2 - 4 of 3 Reviews',''):
            self.product.write_text(original);self.alter(lambda d:d.update(pagination=pagination))
            with self.assertRaises(ValueError):self.build()
    def test_missing_and_conflicting_product_quarantined_not_review_loss(self):
        def change(d):
            for index,rows in [(0,[['Product ID:','Not provided']]),(1,[['Product ID:','p2'],['Product ID:','other']])]:
                d['observations'][index]['rows']=rows;d['observations'][index]['dialog_text']='\n'.join(a+' '+b for a,b in rows)
        self.alter(change);run,summary=self.build()
        self.assertEqual(summary['binding_status_counts']['QUARANTINED_PRODUCT_EVIDENCE'],2)
        self.assertEqual(drillthrough_product(run,self.base,'1')['review']['product_mapping_status'],'source_product_evidence_quarantined')
        self.assertEqual(query_products(run,self.base)['observed_review_volume'],3)
        self.assertEqual(query_products(run,self.base,filters={'source_brand':'Kidde'})['observed_review_volume'],1)
    def test_source_seals_and_immutable_attempts(self):
        run,_=self.build()
        with self.assertRaises(FileExistsError):self.build()
        copied=run/'raw'/self.product.name;copied.chmod(0o644);copied.write_text('tamper')
        self.assertFalse(verify_products(run,self.base))
        with self.assertRaises(ValueError):query_products(run,self.base)
    def test_body_status_word_never_overrides_footer(self):
        card=json.loads(self.page.read_text())['cards'][1]
        self.assertIn('Approved',card['visible_text']);self.assertEqual(moderation_from_card(card)['source_moderation_status'],'Rejected')
        card['visible_text']='Approved in body only'
        with self.assertRaises(ValueError):moderation_from_card(card)
    def test_changed_base_seal_and_ambiguous_catalog(self):
        self.catalog.write_text(self.catalog.read_text()+'p1,Other,Kidde,Smoke,unapproved\n')
        run,summary=self.build();self.assertEqual(summary['catalog_binding_counts']['AMBIGUOUS_CATALOG_ID'],1)
        self.assertEqual(query_products(run,self.base,filters={'source_product_id':'p1'})['observed_review_volume'],1)
        raw=self.base/'raw'/self.page.name;raw.chmod(0o644);raw.write_text('tamper')
        self.assertFalse(verify_products(run,self.base))

if __name__=='__main__':unittest.main()
