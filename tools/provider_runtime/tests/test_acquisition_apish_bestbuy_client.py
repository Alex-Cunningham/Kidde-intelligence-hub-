"""Invented test fixtures only; no retailer collection or ingestion."""
import copy
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from src.acquisition.apish_bestbuy_client import ApishBestBuyEvaluation, EvaluationError, _request
from src.acquisition.apish_bestbuy_probe import audit_payload


def fixture():
    row={'id':'00000000-0000-3000-8000-000000000001','title':'Invented fixture','text':'Unchanged  text',
         'rating':4,'submitted':'2020-10-23T10:19:06.000-05:00','verified_purchase':None,'incentivized':None,'sku':None,
         'raw':{'id':'00000000-0000-3000-8000-000000000001','title':'Invented fixture','text':'Unchanged  text',
                'rating':4,'submissionTime':'2020-10-23T10:19:06.000-05:00',
                'writeCommentUrl':'/site/reviews/submission/123/review/456?campaignid=RR_&return=',
                'badges':{'VerifiedPurchaser':{},'Incentivized':{}}}}
    return {'sku':'123','page':1,'applied_filters':{'sort':'newest','rating':None,'verified_purchase':None},
            'total_results':1,'total_pages':3,'next_page':2,'reviews':[row],
            'raw':{'currentPage':1,'pageSize':20,'totalPages':3,'totalResults':1}}


class ApishBestBuyTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        env=patch.dict(os.environ,{'TEST_APISH_KEY':'private-test-secret'});env.start();self.addCleanup(env.stop)
        self.calls=[]

    def transport(self,params,timeout,max_bytes):
        self.calls.append(params.copy());p=fixture();p['page']=int(params['page']);p['raw']['currentPage']=p['page'];p['next_page']=p['page']+1 if p['page']<3 else None
        return 200,{},json.dumps(p).encode()

    def client(self,**kwargs):
        return ApishBestBuyEvaluation(credential_env='TEST_APISH_KEY',output_dir=Path(self.tmp.name)/'out',
                               evaluation_authorized=True,transport=kwargs.pop('transport',self.transport),**kwargs)

    def test_badges_and_ids_not_inferred_or_promoted(self):
        r=audit_payload(fixture(),sku='123')
        self.assertTrue(r['schema_usable_for_evaluation'])
        self.assertEqual(r['counts']['with_comment_url_review_id'],1)
        self.assertEqual(r['counts']['explicit_review_sku'],0)
        self.assertEqual(r['counts']['badges_present'],1)
        self.assertFalse(r['syndication_verified'])
        self.assertFalse(r['own_reviewed_product_identity_verified'])
        self.assertFalse(r['production_evidence_eligible'])
        self.assertNotIn('Unchanged',json.dumps(r))

    def test_raw_disagreement_identity_and_dates(self):
        for field,value in [('id','bad'),('text','changed'),('rating',1),('submissionTime','changed')]:
            p=fixture();p['reviews'][0]['raw'][field]=value
            self.assertFalse(audit_payload(p,sku='123')['schema_usable_for_evaluation'])
        for field,value in [('sku','456'),('page',2),('total_pages',0)]:
            p=fixture();p[field]=value
            self.assertFalse(audit_payload(p,sku='123')['schema_usable_for_evaluation'])
        for stamp in ('2020-10-23T10:19:06','2099-01-01T00:00:00Z'):
            p=fixture();p['reviews'][0]['submitted']=stamp;p['reviews'][0]['raw']['submissionTime']=stamp
            self.assertFalse(audit_payload(p,sku='123')['schema_usable_for_evaluation'])

    def test_duplicate_ids_and_comment_url_mismatch(self):
        p=fixture();p['reviews'].append(copy.deepcopy(p['reviews'][0]))
        self.assertIn('DUPLICATE_REVIEW_IDS',audit_payload(p,sku='123')['errors'])
        p=fixture();p['reviews'][0]['raw']['writeCommentUrl']='/site/reviews/submission/789/review/456'
        self.assertFalse(audit_payload(p,sku='123')['schema_usable_for_evaluation'])

    def test_private_evidence_and_durable_budget(self):
        c=self.client();r=c.page(sku='123')
        self.assertEqual(r['network_requests'],1)
        self.assertEqual(r['ingested_observations'],0)
        self.assertNotIn('private-test-secret',json.dumps(r))
        path=Path(self.tmp.name)/'out'/'response-01.json'
        self.assertEqual(path.stat().st_mode&0o777,0o600)
        self.assertEqual(json.loads(path.read_bytes()),fixture())
        resumed=self.client(resume=True)
        with self.assertRaisesRegex(EvaluationError,'BUDGET'):resumed.page(sku='123',page=2)
        with self.assertRaisesRegex(EvaluationError,'CHANGED'):self.client(request_budget=2,resume=True)

    def test_repeated_page_stops(self):
        c=self.client(request_budget=3);c.page(sku='123');r=c.page(sku='123',page=2)
        self.assertIn('REPEATED_PAGE_REVIEW_IDS',r['errors'])
        with self.assertRaises(EvaluationError):self.client(request_budget=3,resume=True).page(sku='123',page=3)

    def test_secret_echo_no_persistence(self):
        c=self.client(transport=lambda *args:(200,{},b'{"key":"private-test-secret"}'))
        with self.assertRaisesRegex(EvaluationError,'CREDENTIAL_ECHO'):c.page(sku='123')
        self.assertFalse((Path(self.tmp.name)/'out'/'response-01.json').exists())

    def test_unknown_dispatch_stops_resume_and_redacts(self):
        def fail(*args):raise ValueError('private-test-secret')
        c=self.client(request_budget=2,transport=fail)
        with self.assertRaises(EvaluationError) as e:c.page(sku='123')
        self.assertNotIn('private-test-secret',str(e.exception))
        with self.assertRaisesRegex(EvaluationError,'SESSION_STOPPED'):self.client(request_budget=2,resume=True).page(sku='123',page=2)

    def test_rate_limit_redirect_error_and_bound(self):
        for status,raw in [(429,b'{}'),(302,b'{}'),(401,b'{"error":"private failure"}'),(200,b'invalid')]:
            with tempfile.TemporaryDirectory() as tmp:
                c=ApishBestBuyEvaluation(credential_env='TEST_APISH_KEY',output_dir=Path(tmp)/'out',evaluation_authorized=True,
                    transport=lambda *args:(status,{'Retry-After':'120'},raw))
                r=c.page(sku='123');self.assertTrue(r['session_stopped'])
                if status==429:self.assertEqual(r['retry_after_seconds'],120)
        with self.assertRaises(EvaluationError):self.client(request_budget=11)

    def test_transport_header_only_key_and_fixed_host(self):
        class Response:
            status=302
            def getheaders(self):return []
            def read1(self,n):return b''
        with patch('src.acquisition.apish_bestbuy_client.http.client.HTTPSConnection') as cls:
            cls.return_value.getresponse.return_value=Response()
            _request({'api_key':'private-test-secret','sku':'123','sort':'newest','page':'1'},1,100)
            cls.assert_called_once_with('api.api.sh',timeout=1)
            args,kwargs=cls.return_value.request.call_args
            self.assertEqual(args[0],'GET');self.assertTrue(args[1].startswith('/bestbuy/v1/reviews?'))
            self.assertNotIn('private-test-secret',args[1]);self.assertNotIn('api_key',args[1])
            self.assertEqual(kwargs['headers']['x-api-key'],'private-test-secret')
            self.assertEqual(cls.return_value.request.call_count,1)

if __name__=='__main__':unittest.main()
