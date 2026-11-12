"""Synthetic Home Depot fixtures; no live requests."""
import copy
import hashlib
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from src.acquisition.scavio_homedepot_client import ScavioHomeDepotEvaluation, EvaluationError, _request
from src.acquisition.scavio_homedepot_probe import audit_payload


def payload():
    return {'credits_used':2,'credits_remaining':44,'response_time':1,'data':{
        'item_id':'337593875','product_name':'Synthetic fixture','url':'https://www.homedepot.com/p/fixture/337593875',
        'page':1,'page_size':30,'start_index':1,'sort':'photoreview','count':1,'total_pages':2,'total_results':31,
        'reviews':[{'id':'123','rating':5,'rating_max':5,'title':None,'text':'  literal\ntext\t ',
                    'submitted_at':'2026-01-01T03:00:00.000+00:00','syndicated':False,'syndication_source':None}]}}


class HomeDepotTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.path=Path(self.tmp.name)/'session'
        env=patch.dict(os.environ,{'TEST_SCAVIO':'private-synthetic-key'});env.start();self.addCleanup(env.stop)
    def client(self,transport,**kwargs):
        return ScavioHomeDepotEvaluation(credential_env='TEST_SCAVIO',output_dir=self.path,evaluation_authorized=True,transport=transport,**kwargs)
    def test_exact_request_raw_and_default_order(self):
        raw=json.dumps(payload()).encode();seen=[]
        def transport(params,*_):seen.append(params);return 200,{},raw
        r=self.client(transport).page('337593875')
        self.assertEqual(seen[0]['body'],{'item_id':'337593875','page':1})
        self.assertTrue(r['schema_usable_for_evaluation']);self.assertEqual(r['provider'],'Scavio Home Depot')
        self.assertEqual(r['expected'],{'item_id':'337593875','page':1})
        self.assertIn('PHOTO_REVIEW_ORDER_NOT_CHRONOLOGICAL',r['warnings'])
        self.assertEqual((self.path/r['evidence']['file']).read_bytes(),raw)
        self.assertEqual(r['evidence']['sha256'],hashlib.sha256(raw).hexdigest())
    def test_repeat_across_resumed_session(self):
        def transport(params,*_):
            obj=payload();obj['data']['page']=params['body']['page'];return 200,{},json.dumps(obj).encode()
        self.client(transport,request_budget=2).page('337593875')
        r=self.client(transport,request_budget=2,resume=True).page('337593875',page=2)
        self.assertIn('REPEATED_PAGE_REVIEW_IDS',r['errors'])
    def test_invalid_identity_scale_order_and_url(self):
        for field,value in [('item_id','1'),('sort','newest'),('url','https://evil.invalid/p/337593875')]:
            with self.subTest(field=field):
                obj=payload();obj['data'][field]=value
                self.assertFalse(audit_payload(obj,item_id='337593875')['schema_usable_for_evaluation'])
        obj=payload();obj['data']['reviews'][0]['rating_max']=10
        self.assertFalse(audit_payload(obj,item_id='337593875')['schema_usable_for_evaluation'])
    def test_literal_null_syndication_unchanged(self):
        obj=payload();obj['data']['reviews'][0].update(text=None,syndicated=True);before=copy.deepcopy(obj)
        r=audit_payload(obj,item_id='337593875')
        self.assertEqual(before,obj);self.assertFalse(r['syndication_source_verified'])
        self.assertIn('MISSING_BODY_IS_NOT_PROOF_OF_RATING_ONLY_OBSERVATION',r['warnings'])
    def test_rate_limit_stops_resume_and_echo_not_persisted(self):
        c=self.client(lambda *_:(429,{},b'{}'),request_budget=2)
        self.assertTrue(c.page('337593875')['session_stopped'])
        with self.assertRaises(EvaluationError):self.client(lambda *_:self.fail('network'),request_budget=2,resume=True).page('337593875',page=2)
        self.path=Path(self.tmp.name)/'echo'
        c=self.client(lambda *_:(200,{},b'{"error":"private-synthetic-key"}'))
        with self.assertRaisesRegex(EvaluationError,'CREDENTIAL_ECHO'):c.page('337593875')
        self.assertFalse(list(self.path.glob('response-*')))
    def test_fixed_post_transport(self):
        class Response:
            status=200
            def getheaders(self):return []
            def read1(self,n):return b''
        class Connection:
            sock=None
            def __init__(inner,host,timeout):self.assertEqual(host,'api.scavio.dev')
            def request(inner,method,path,body,headers):
                self.assertEqual((method,path),('POST','/api/v1/homedepot/reviews'))
                self.assertEqual(headers['Authorization'],'Bearer fixture')
                self.assertEqual(json.loads(body),{'item_id':'337593875','page':1})
            def getresponse(inner):return Response()
            def close(inner):pass
        with patch('src.acquisition.scavio_homedepot_client.http.client.HTTPSConnection',Connection):
            _request({'secret':'fixture','body':{'item_id':'337593875','page':1}},1,100)
