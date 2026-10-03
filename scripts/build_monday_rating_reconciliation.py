#!/usr/bin/env python3
"""Cross-axis rating and source Product ID composition reconciliation."""
from __future__ import annotations
import collections
import hashlib
import json
from pathlib import Path
import build_monday_intelligence as base

ROOT=Path(__file__).resolve().parents[1]
BASE=ROOT/'exports/monday_intelligence_2026-10-03.json'
SENS=ROOT/'exports/monday_moderation_sensitivity_2026-10-03.json'
OUTPUT=ROOT/'exports/monday_rating_reconciliation_2026-10-03.json'
BASE_SHA='331edebc55486883556c16ff1ed6da6440d2e202f9179f6a5db9cb7ae9672146'
SENS_SHA='bdd121e60acc3de1f8f47662aa81769cba16b0ff3ff53e45c1bc74774a5e05a3'
EARLY='jan_aug_2024';LATER='sep_2024_present'

def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()
def metrics(rows):return base.summary(rows)
def p4(x):return round(x,4)

def product_mix(rows):
 grouped=collections.defaultdict(lambda:{EARLY:[],LATER:[]})
 for r in rows:grouped[r['source_product_id']][base.period(r)].append(r)
 early_only=[(pid,v) for pid,v in grouped.items() if v[EARLY] and not v[LATER]]
 later_only=[(pid,v) for pid,v in grouped.items() if v[LATER] and not v[EARLY]]
 common=[(pid,v) for pid,v in grouped.items() if v[EARLY] and v[LATER]]
 stable=[(pid,v) for pid,v in common if len(v[EARLY])>=20 and len(v[LATER])>=20]
 def bucket(items,p):return metrics([r for _,v in items for r in v[p]])
 def compare(items):
  a=bucket(items,EARLY);b=bucket(items,LATER)
  fixed=p4(sum(len(v[EARLY])/a['n']*(sum(int(r['rating']) for r in v[LATER])/len(v[LATER])) for _,v in items)) if a['n'] else None
  equal_early=p4(sum(sum(int(r['rating']) for r in v[EARLY])/len(v[EARLY]) for _,v in items)/len(items)) if items else None
  equal_later=p4(sum(sum(int(r['rating']) for r in v[LATER])/len(v[LATER]) for _,v in items)/len(items)) if items else None
  return {'source_product_ids':len(items),'earlier':a,'later':b,'later_mean_at_earlier_source_product_id_weights':fixed,'fixed_weight_later_minus_earlier':p4(fixed-a['average_rating']) if fixed is not None else None,'equal_id_mean_earlier':equal_early,'equal_id_mean_later':equal_later,'scope':'observed source Product IDs only; not approved models, sales exposure or causal adjustment'}
 return {'all_source_product_ids':len(grouped),'earlier_only':{'source_product_ids':len(early_only),'earlier':bucket(early_only,EARLY)},'later_only':{'source_product_ids':len(later_only),'later':bucket(later_only,LATER)},'common_support':compare(common),'stable_20_each_period':compare(stable)}

def build(rows):
 if len(rows)!=4450 or len({r['external_review_id'] for r in rows})!=4450:raise ValueError('native ID population drift')
 statuses={'all_statuses':rows,'approved_only':[r for r in rows if r['source_moderation_status']=='Approved'],'rejected_only':[r for r in rows if r['source_moderation_status']=='Rejected'],'pending_only':[r for r in rows if r['source_moderation_status']=='Pending']}
 cells={}
 for s,rr in statuses.items():
  cells[s]={'all_ui_posted_dates':metrics(rr),EARLY:metrics([r for r in rr if base.period(r)==EARLY]),LATER:metrics([r for r in rr if base.period(r)==LATER])}
  cells[s]['later_minus_earlier_mean']=p4(cells[s][LATER]['average_rating']-cells[s][EARLY]['average_rating']) if cells[s][EARLY]['n'] and cells[s][LATER]['n'] else None
 return {'schema_version':1,'source_csv_sha256':sha(base.SOURCE/'CanonicalReview.csv'),'pinned_inputs':{'all_status_intelligence_sha256':BASE_SHA,'moderation_sensitivity_sha256':SENS_SHA},'identity':{'native_source_review_ids':4450,'duplicate_native_source_review_ids':0,'rating_eligible_reviews':4450,'invalid_or_missing_rating_reviews':0,'date_filter':'source UI Jan 1 2024-present submission filter; individual submission dates blank','analytical_date':'UI displayed Posted proxy','earlier_boundaries_inclusive':['2024-01-01','2024-08-31'],'later_boundaries_inclusive':['2024-09-01','2026-09-30'],'unobserved_future_months_not_zero':True},'rating_cells':cells,'product_mix':{'all_statuses':product_mix(rows),'approved_only':product_mix(statuses['approved_only'])},'explanation':{'moderation_axis':'All 4450 across both periods mean 2.7191 versus Approved 4270 across both periods mean 2.7429. This is not a before/after time comparison. Approved is review moderation status, not product-mapping approval.','time_axis':'All statuses: 1355 earlier UI Posted reviews mean 3.1070 versus 3095 later UI Posted reviews mean 2.5493. These are distinct period denominators.','population_boundary':'No archive or 909 network destination observations included; no source Product ID promoted to approved Model.','causal_claim':False}}

def main():
 if sha(BASE)!=BASE_SHA or sha(SENS)!=SENS_SHA:raise ValueError('pinned input hash mismatch')
 rows,_,source_hash=base.load();out=build(rows)
 if source_hash!=out['source_csv_sha256']:raise ValueError('source hash mismatch')
 original=json.loads(BASE.read_text());sensitivity=json.loads(SENS.read_text())
 if out['rating_cells']['all_statuses']['all_ui_posted_dates']['rating_sum']!=original['overall']['rating_sum'] or out['rating_cells']['approved_only']['all_ui_posted_dates']['rating_sum']!=sensitivity['overall']['approved_only']['rating_sum']:raise ValueError('upstream total drift')
 OUTPUT.write_text(json.dumps(out,indent=2,sort_keys=True)+'\n')
 print(json.dumps({'ratings':out['rating_cells']['all_statuses']['all_ui_posted_dates']['n'],'common_ids':out['product_mix']['all_statuses']['common_support']['source_product_ids'],'stable_ids':out['product_mix']['all_statuses']['stable_20_each_period']['source_product_ids'],'sha256':sha(OUTPUT)},indent=2))
if __name__=='__main__':main()
