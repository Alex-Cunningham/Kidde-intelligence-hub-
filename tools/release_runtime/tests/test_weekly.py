import copy
import json
import tempfile
import unittest
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pipeline import Releases, canonical, sha
from weekly import load_batch, process
from http_destination import HttpDestination
from test_pipeline import row, Sink


class WeeklyTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.root = Path(self.tmp.name)
        self.rows = [row('Walmart:102', Written=0, Month='2026-10', Year='2026')]
        rows_hash = sha(canonical(self.rows).encode())
        def write(name, value):
            raw = json.dumps(value).encode(); (self.root/name).write_bytes(raw)
            return {'path': name, 'sha256': sha(raw)}
        self.manifest = {'retailer': 'Walmart', 'batch_id': 'batch1',
            'accepted_parent': 'baseline', 'contract_sha256': 'c'*64,
            'normalized_rows': write('rows.json', self.rows), 'proofs': {}}
        for name in ('source_identity','own_product','source_date','historical_holds'):
            self.manifest['proofs'][name] = write(name+'.json', {
                'result': 'PASS', 'retailer': 'Walmart', 'rows_sha256': rows_hash,
                'observation_keys': ['Walmart:102']})
        self.manifest['importer_result'] = write('importer.json', {
            'rows_sha256': rows_hash, 'first_imported': 1, 'replay_imported': 0,
            'replay_duplicates': 1, 'quarantined': 0})
        self.config = {'source_routes': {'Walmart': {'status':'QUALIFIED_WEEKLY_DELTA',
                                                    'contract_sha256':'c'*64}}}
        self.save()
        self.base = self.root/'base.json'; self.base.write_text(json.dumps([row()]))
        self.store = Releases(self.root/'db.sqlite3')
        self.store.seed(self.base, sha(self.base.read_bytes()), 'baseline', {'Walmart:423286309':'held'})
    def tearDown(self): self.store.db.close(); self.tmp.cleanup()
    def save(self):
        self.path = self.root/'manifest.json'
        self.path.write_text(json.dumps(self.manifest)); self.digest = sha(self.path.read_bytes())
    def load(self):
        return load_batch(self.path, expected_manifest_sha256=self.digest,
                          source_config=self.config['source_routes'])
    def test_qualified_cycle_with_three_destinations_and_replay(self):
        sinks = {n:Sink() for n in ('reporting','powerbi-source','powerbi-model')}
        result = process(self.store,self.path,self.digest,self.config,sinks)
        replay = process(self.store,self.path,self.digest,self.config,sinks)
        self.assertEqual(result['active_release'],replay['active_release'])
        self.assertEqual(2,len(self.store.rows()))
        self.assertTrue(all(s.calls==1 for s in sinks.values()))
    def test_amazon_cannot_run_even_if_contract_claims_qualified(self):
        self.manifest['retailer']='Amazon';self.save()
        self.config['source_routes']['Amazon']={'status':'QUALIFIED_WEEKLY_DELTA'}
        with self.assertRaisesRegex(ValueError,'PAUSED'):self.load()
    def test_unqualified_source_blocked(self):
        self.config['source_routes']['Walmart']['status']='BLOCKED_LISTING_PROVENANCE'
        with self.assertRaisesRegex(ValueError,'NOT_QUALIFIED'):self.load()
    def test_tampered_artifact_aborts(self):
        (self.root/'rows.json').write_text('[]')
        with self.assertRaisesRegex(ValueError,'HASH_MISMATCH'):self.load()
    def test_wrong_contract_aborts(self):
        self.manifest['contract_sha256']='d'*64;self.save()
        with self.assertRaisesRegex(ValueError,'CONTRACT_HASH_MISMATCH'):self.load()
    def test_artifact_cannot_escape_batch(self):
        self.manifest['normalized_rows']['path']='../outside.json';self.save()
        with self.assertRaisesRegex(ValueError,'OUTSIDE_BATCH'):self.load()
    def test_missing_proof_never_writes(self):
        del self.manifest['proofs']['own_product'];self.save()
        with self.assertRaises(KeyError):self.load()
        self.assertEqual(self.store.active(),'baseline')
    def test_failed_model_readback_keeps_active_baseline(self):
        class BadModel(Sink):
            def verify(self,envelope):return False
        sinks={n:Sink() for n in ('reporting','powerbi-source')};sinks['powerbi-model']=BadModel()
        with self.assertRaisesRegex(ValueError,'POSTFLIGHT_FAILED'):
            process(self.store,self.path,self.digest,self.config,sinks)
        self.assertEqual(self.store.active(),'baseline')
    def test_http_redirect_is_not_followed(self):
        sink=HttpDestination('https://approved.example/publish?sig=secret',['approved.example'],
                             transport=lambda _: (302,b'{}'))
        with self.assertRaisesRegex(ValueError,'RESPONSE_REJECTED'):sink.verify({'release':'r'})
    def test_http_status_alone_is_not_delivery(self):
        sink=HttpDestination('https://approved.example/publish',['approved.example'],
                             transport=lambda _: (200,b'{"status":"ok"}'))
        self.assertFalse(sink.verify({'release':'r'}))
    def test_endpoint_host_is_fixed(self):
        with self.assertRaisesRegex(ValueError,'UNAPPROVED'):
            HttpDestination('https://unapproved.example/',['approved.example'])
    def test_http_readback_must_match_actual_stored_rows(self):
        envelope={'release':'r','rows':[row()]}
        stored=copy.deepcopy(envelope);stored['rows'][0]['Rating']=1
        sink=HttpDestination('https://approved.example/publish',['approved.example'],
            transport=lambda _: (200,json.dumps({'envelope':stored}).encode()))
        self.assertFalse(sink.verify(envelope))


if __name__=='__main__':unittest.main()
