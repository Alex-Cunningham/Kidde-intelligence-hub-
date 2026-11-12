import copy
import json
import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from control import ControlError, Escrow, digest
from run import validate_targets


class MemoryStore:
    def __init__(self, config):
        self.value = {'schema_version': 1, 'allocation_sha256': digest(config),
                      'attempts': {}, 'account_holds': {}, 'route_holds': {}}
        self.fail = False
    def read(self):
        return copy.deepcopy(self.value)
    def commit(self, value):
        if self.fail:
            raise ControlError('CAS_FAILED')
        self.value = copy.deepcopy(value)


class ProviderControlTests(unittest.TestCase):
    def setUp(self):
        self.config = {'expires_at': '2026-11-30T00:00:00+00:00', 'accounts': {
            'apish': {'units': 2, 'canonical_reservation': {
                'dispatch_permitted': True, 'max_extra_cents': 0, 'units': 2}}}}
        self.store = MemoryStore(self.config)
        self.escrow = Escrow(self.store, self.config,
            now=lambda: datetime(2026,11,12,tzinfo=timezone.utc))
    def test_duplicate_dispatch_rejected(self):
        self.escrow.reserve('a','apish','lowes',1)
        with self.assertRaisesRegex(ControlError,'NO_REPLAY'):
            self.escrow.reserve('a','apish','lowes',1)
    def test_unknown_outcome_blocks_provider_across_routes_and_runs(self):
        self.escrow.reserve('a','apish','lowes',1)
        other=Escrow(self.store,self.config,now=self.escrow.now)
        with self.assertRaisesRegex(ControlError,'OUTCOME_UNKNOWN'):
            other.reserve('b','apish','bestbuy',1)
    def test_failed_cas_never_authorizes_dispatch(self):
        self.store.fail=True
        with self.assertRaises(ControlError):self.escrow.reserve('a','apish','lowes',1)
        self.assertEqual(self.escrow.state['attempts'],{})
    def finish(self, **kwargs):
        self.escrow.finish('a',response_sha256='a'*64,actual_units=kwargs.get('cost',1),
                           status=kwargs.get('status',200),schema_ok=kwargs.get('valid',True))
    def test_success_reservations_do_not_refund_or_reset(self):
        self.escrow.reserve('a','apish','lowes',2);self.finish(cost=1)
        with self.assertRaisesRegex(ControlError,'EXHAUSTED'):
            self.escrow.reserve('b','apish','lowes',1)
    def test_auth_failure_blocks_all_routes_on_account(self):
        self.escrow.reserve('a','apish','lowes',1);self.finish(status=403)
        with self.assertRaisesRegex(ControlError,'SOURCE_HOLD'):
            self.escrow.reserve('b','apish','bestbuy',1)
    def test_schema_failure_holds_only_route(self):
        self.escrow.reserve('a','apish','lowes',1);self.finish(valid=False)
        self.escrow.reserve('b','apish','bestbuy',1)
        self.assertEqual(len(self.escrow.state['attempts']),2)
    def test_missing_cost_fails_closed(self):
        self.escrow.reserve('a','apish','lowes',1);self.finish(cost=None)
        self.assertTrue(self.escrow.state['account_holds'])
    def test_overrun_fails_closed(self):
        self.escrow.reserve('a','apish','lowes',1);self.finish(cost=5)
        self.assertTrue(self.escrow.state['account_holds'])
    def test_expiry_rejects_calls(self):
        self.escrow.now=lambda:datetime(2026,12,1,tzinfo=timezone.utc)
        with self.assertRaisesRegex(ControlError,'EXPIRED'):
            self.escrow.reserve('a','apish','lowes',1)
    def test_config_change_cannot_reset_balances(self):
        changed=copy.deepcopy(self.config);changed['accounts']['apish']['units']=100
        with self.assertRaisesRegex(ControlError,'ALLOCATION_CHANGED'):
            Escrow(self.store,changed)
    def test_canonical_allocation_required(self):
        self.config['accounts']['apish']['canonical_reservation']['dispatch_permitted']=False
        with self.assertRaisesRegex(ControlError,'CANONICAL_RESERVATION'):
            self.escrow.reserve('a','apish','lowes',1)
    def test_real_targets_are_exact(self):
        targets=json.loads((Path(__file__).resolve().parents[1]/'config/targets.json').read_text())
        validate_targets(targets)
        broken=copy.deepcopy(targets);broken[0]['binding']['retailer']='Best Buy'
        with self.assertRaisesRegex(ValueError,'BINDING'):
            validate_targets(broken)
    def test_duplicate_or_backfill_targets_rejected(self):
        targets=json.loads((Path(__file__).resolve().parents[1]/'config/targets.json').read_text())
        with self.assertRaises(ValueError):validate_targets(targets+[targets[0]])
        targets[0]['page']=2
        with self.assertRaises(ValueError):validate_targets(targets)

    def refusal(self):
        import hashlib
        raw=json.dumps({'success':False,'error':"this API key isn't allowed to call /amazon/v1/reviews: its allowed endpoints are set at https://app.api.sh/keys",'allowed_routes':['/lowes/*']}).encode()
        self.escrow.reserve('a','apish','apish_amazon',1)
        self.escrow.finish('a',response_sha256=hashlib.sha256(raw).hexdigest(),actual_units=None,status=403,schema_ok=False)
        return raw

    def test_exact_endpoint_refusal_does_not_globally_block_healthy_routes(self):
        raw=self.refusal()
        self.escrow.isolate_verified_endpoint_refusal('a',raw)
        self.assertNotIn('apish',self.escrow.state['account_holds'])
        self.escrow.reserve('b','apish','apish_lowes',1)
        with self.assertRaisesRegex(ControlError,'SOURCE_HOLD'):
            self.escrow.reserve('c','apish','apish_amazon',1)
        self.assertEqual(self.escrow.state['attempts']['a']['reserved_units'],1)

    def test_refusal_resolution_requires_original_response_bytes(self):
        self.refusal()
        with self.assertRaisesRegex(ControlError,'HASH_MISMATCH'):
            self.escrow.isolate_verified_endpoint_refusal('a',b'{}')

    def test_endpoint_resolution_cannot_clear_other_unknown_outcome(self):
        raw=self.refusal()
        self.escrow.state['attempts']['other']={'provider':'apish','state':'dispatching'}
        with self.assertRaisesRegex(ControlError,'OTHER_ACCOUNT_FAILURE'):
            self.escrow.isolate_verified_endpoint_refusal('a',raw)

    def test_refusal_resolution_preserves_original_receipt_and_is_idempotent(self):
        raw=self.refusal();prior=copy.deepcopy(self.escrow.state['attempts'])
        self.escrow.isolate_verified_endpoint_refusal('a',raw)
        self.escrow.isolate_verified_endpoint_refusal('a',raw)
        self.assertEqual(self.escrow.state['attempts'],prior)

if __name__=='__main__':unittest.main()
