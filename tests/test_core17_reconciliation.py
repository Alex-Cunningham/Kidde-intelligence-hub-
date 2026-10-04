"""Guard roster authority, bounded class approval, and no inferred review mappings."""
import json,unittest,hashlib
from pathlib import Path
R=Path(__file__).resolve().parents[1]
def read(p):return json.loads((R/p).read_text())
class Core17Tests(unittest.TestCase):
 def setUp(self):
  self.roster=read('data/reference/core17_authoritative_roster_2026-10-03.json');self.result=read('exports/core17_authoritative_reconciliation_2026-10-03.json')
 def test_exact_authoritative_membership_and_ring(self):
  expected=['20SDR','20SD10','20SD10-V','20SAR','20SA10','30CUDR','30CUDR-V','30CUAR','30CUAR-V','30CUA10','30CUA10-V','P4010ACSCO-WF','P4010ACSCOAQ-WF','RGSAR-RW','RGSDR-RW','RGCUAR-RW','RGCUDR-RW']
  self.assertEqual([x['authoritative_model'] for x in self.roster['entries']],expected)
  self.assertEqual([x['core_number'] for x in self.roster['entries']],list(range(1,18)))
  self.assertFalse(self.roster['ring_identifier']['alias_equivalence_approved'])
  ring=self.result['core_models'][-1];self.assertEqual(ring['governance_state'],'BLOCKED_CONFLICT');self.assertEqual(ring['known_aliases'][0]['value'],'RGUCDR-RW')
 def test_only_explicit_class_decision_approved(self):
  ds=read('data/manual/core17_scoped_governance_decisions_2026-10-03.json')['decisions'];self.assertEqual(len(ds),1);d=ds[0]
  self.assertEqual((d['source_product_id'],d['catalog_model'],d['approved_physical_class'],d['decision']),('21007582','i5000','Smoke','APPROVED'))
  for key in ['review_identity_mapping_approved','source_to_sku_variant_approved','other_decisions_approved','production_apply_authorized','production_applied']:self.assertIs(d[key],False)
  self.assertNotIn('i5000',[x['authoritative_model'] for x in self.roster['entries']])
 def test_counts_states_and_no_review_promotion(self):
  es=self.result['core_models'];c=self.result['counts'];self.assertEqual((c['core_total'],c['identity_candidate'],c['blocked'],c['no_review_evidence']),(17,16,1,0));self.assertEqual((sum(x['potential_native'] for x in es),sum(x['potential_archive'] for x in es)),(976,120))
  for e in es:
   self.assertTrue(e['core_confirmed']);self.assertFalse(e['attribution_approved']);self.assertIsNone(e['canonical_v2_model_key']);self.assertEqual(e['governed_native_attributable']+e['governed_archive_attributable'],0);self.assertTrue(e['existing_canonical_legacy_keys'])
  self.assertEqual(len({x['source_product_id'] for e in es for x in e['source_products']}),17)
  independent=read('exports/core17_review_evidence_2026-10-03.json')
  counts={x['core_model_code']:x['potential_review_counts'] for x in independent['models']}
  for e in es:
   self.assertEqual(e['potential_native'],counts[e['authoritative_model']]['native_2024_present_distinct_review_ids']);self.assertEqual(e['potential_archive'],counts[e['authoritative_model']]['archive_pre2024_distinct_review_ids'])
  self.assertEqual(self.result['frozen_review_volume'],{'native_primary':4450,'archive':4470,'network_destination_observations':909})
 def test_queues_partition_source_population_without_double_count(self):
  q=self.result['queues'];self.assertEqual({k:len(v) for k,v in q.items()},{'A':16,'B':172,'C':133});allrows=sum(q.values(),[]);self.assertEqual(len({x['source_product_id'] for x in allrows}),321)
  self.assertEqual((sum(x['native_potential'] for x in allrows),sum(x['archive_potential'] for x in allrows)),(4450,4470));self.assertEqual(sum(x['native_potential'] for x in q['A']),938);self.assertEqual(q['A'][0]['model'],'20SD10');self.assertTrue(all(not x['identity_approved'] for x in allrows))
  self.assertEqual([x['source_product_id'] for x in allrows if x['physical_class_annotation_approved']],['21007582'])
 def test_input_binding_and_safe_bi_recommendation(self):
  for p in ['data/reference/core17_authoritative_roster_2026-10-03.json','data/manual/core17_scoped_governance_decisions_2026-10-03.json','exports/core17_listing_evidence_2026-10-03.json']:
   self.assertEqual(hashlib.sha256((R/p).read_bytes()).hexdigest(),self.result['input_sha256'][p])
  b=self.result['power_bi_recommendation'];self.assertFalse(b['apply_now']);self.assertFalse(b['publish']);self.assertTrue(b['non_core_preserved']);self.assertTrue(b['approved_attribution_bridge_required'])
  for e in self.result['core_models']:
   self.assertTrue(all(not x['live_verified_this_run'] for x in e['legacy_listing_links']))
if __name__=='__main__':unittest.main()
