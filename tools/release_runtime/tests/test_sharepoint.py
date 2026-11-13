import copy,json,sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from pipeline import canonical,metrics,sha
from sharepoint import GraphSource
from test_pipeline import row


def envelope(release,rows):
    return dict(schema_version=1,release=release,sha256=sha(canonical(rows).encode()),
                expected_rows=len(rows),metrics=metrics(rows),rows=rows)


class SharePointTests(unittest.TestCase):
    def setUp(self):
        self.stored=envelope('base',[row()]);self.writes=[];self.download_headers=None
        self.source=GraphSource('b!drive','file123','not-a-real-token',
                                expected_parent='base',transport=self.transport,conditional_replace_verified=True)
    def transport(self,method,url,headers,body):
        if method=='PUT':
            self.writes.append(headers);self.stored=json.loads(body)
            return 200,{},b'{}'
        if '?$select' in url:
            return 200,{},json.dumps({'name':'accepted-model-data.json','eTag':'"version1"'}).encode()
        if url.endswith('/content'):
            return 302,{'location':'https://truepointagency.sharepoint.com/download?temporary-token=redacted'},b''
        self.download_headers=headers
        return 200,{},canonical(self.stored).encode()
    def test_unverified_conditional_write_cannot_dispatch(self):
        self.source._conditional_replace_verified=False
        with self.assertRaisesRegex(ValueError,'NOT_LIVE_VERIFIED'):
            self.source.put(envelope('new',[row(),row('Walmart:102')]),idempotency_key='new')
        self.assertEqual([],self.writes)
    def test_upload_and_exact_readback(self):
        new=envelope('new',[row(),row('Walmart:102')])
        self.source.put(new,idempotency_key='new')
        self.assertTrue(self.source.verify(new))
        self.assertEqual(self.writes[0]['If-Match'],'"version1"')
    def test_graph_token_is_not_forwarded_to_download_url(self):
        self.assertTrue(self.source.verify(self.stored))
        self.assertNotIn('Authorization',self.download_headers)
    def test_replay_does_not_write(self):
        self.source.put(self.stored,idempotency_key='base')
        self.assertEqual([],self.writes)
    def test_source_parent_cannot_be_overwritten(self):
        self.stored['release']='different'
        with self.assertRaisesRegex(ValueError,'STALE_PARENT'):
            self.source.put(envelope('new',[row(),row('Walmart:102')]),idempotency_key='new')
        self.assertEqual([],self.writes)
    def test_existing_rows_must_be_preserved_exactly(self):
        new=envelope('new',[row(Rating=1),row('Walmart:102')])
        with self.assertRaisesRegex(ValueError,'PREFIX_CHANGED'):
            self.source.put(new,idempotency_key='new')
    def test_amazon_append_is_rejected(self):
        new=envelope('new',[row(),row('Amazon:R1',Retailer='Amazon')])
        with self.assertRaisesRegex(ValueError,'AMAZON_PAUSED'):
            self.source.put(new,idempotency_key='new')
    def test_outgoing_seal_must_match(self):
        new=envelope('new',[row(),row('Walmart:102')]);new['expected_rows']=3
        with self.assertRaisesRegex(ValueError,'OUTGOING_SOURCE_SEAL'):
            self.source.put(new,idempotency_key='new')
    def test_redirect_to_another_host_is_rejected(self):
        normal=self.source._transport
        def wrong(method,url,headers,body):
            if url.endswith('/content'):return 302,{'location':'https://unapproved.example/download'},b''
            return normal(method,url,headers,body)
        self.source._transport=wrong
        with self.assertRaisesRegex(ValueError,'UNAPPROVED_GRAPH_DOWNLOAD_HOST'):
            self.source.verify(self.stored)
    def test_etag_conflict_does_not_retry(self):
        normal=self.source._transport;calls=[]
        def conflict(method,url,headers,body):
            if method=='PUT':calls.append(1);return 412,{},b'{}'
            return normal(method,url,headers,body)
        self.source._transport=conflict
        with self.assertRaisesRegex(ValueError,'NO_RETRY'):
            self.source.put(envelope('new',[row(),row('Walmart:102')]),idempotency_key='new')
        self.assertEqual([1],calls)
    def test_missing_fixed_item_ids_fail_closed(self):
        with self.assertRaisesRegex(ValueError,'PINNED_DRIVE'):
            GraphSource('drive','../arbitrary','token',expected_parent='base')


if __name__=='__main__':unittest.main()
