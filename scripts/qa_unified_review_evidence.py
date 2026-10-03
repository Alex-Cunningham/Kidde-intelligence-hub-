#!/usr/bin/env python3
"""Read-only source-grain, lineage, date and UPC audit of the unified local bundle."""
import argparse,json,sqlite3,sys
from collections import defaultdict,Counter
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from src.processing.bazaarvoice_staging.unified_review_evidence import read_csv,verify_bundle
from src.processing.bazaarvoice_staging.stage import sha256

def qa(unified,native,network):
 m=verify_bundle(unified);verify_bundle(native);verify_bundle(network)
 if m['native_input_manifest_sha256']!=sha256(native/'manifest.json') or m['network_input_manifest_sha256']!=sha256(network/'manifest.json'):raise ValueError('source manifest binding changed')
 n=read_csv(unified/'CanonicalReview.csv');w=read_csv(unified/'ReviewDestination.csv');original_n=read_csv(native/'ReviewExplorer.csv');original_w=read_csv(network/'NetworkReviewExplorer.csv');products=read_csv(unified/'SourceProduct.csv');upcs=read_csv(unified/'ProductUPCCandidates.csv')
 if len(n)!=len(original_n) or len(w)!=len(original_w):raise ValueError('source count changed')
 for a,b in zip(n,original_n):
  if any(a[k]!=v for k,v in b.items()):raise ValueError('native field loss or alteration')
 for a,b in zip(w,original_w):
  if any(a[k]!=v for k,v in b.items()):raise ValueError('network field loss or alteration')
 keys={p['source_product_key'] for p in products}
 checks={'native_source_fields_roundtrip':True,'network_source_fields_roundtrip':True,'native_distinct_keys':len({r['canonical_review_key'] for r in n})==len(n),'destination_distinct_keys':len({r['destination_observation_key'] for r in w})==len(w),'source_product_grain':len(keys)==len(products),'all_source_product_foreign_keys':all(r['source_product_key'] in keys for r in n+w),'native_submitted_unknown':all(not r['review_submitted_at'] for r in n),'no_unapproved_bridge_links':all(not r['canonical_review_key'] and r['is_canonical_review_count_eligible']=='False' for r in w),'no_approved_models':all(not r['model_id'] and not r['generation'] for r in n+w),'canonical_customer_count_unknown':m['canonical_customer_review_count'] is None,'no_physical_appended_review_fact':not (unified/'ReviewExplorer.csv').exists()}
 bynative=defaultdict(list);links=defaultdict(set)
 for r in n:bynative[r['source_product_key']].append(r)
 for r in upcs:links[r['network_source_product_key']].add(r['native_source_product_key'])
 weak=set()
 for r in w:
  for key in links[r['source_product_key']]:
   for t in bynative[key]:
    if r['review_submission_date']==t['ui_displayed_posted_date'] and r['rating']==t['rating']:weak.add((t['canonical_review_key'],r['destination_observation_key']))
 periods={}
 for source,rows,datefield in [('native',n,'ui_displayed_posted_date'),('network',w,'review_submission_date')]:
  for label,start,end in [('pre','2024-01-01','2024-09-01'),('post','2024-09-01','2026-10-04'),('August2026','2026-08-01','2026-09-01')]:
   selected=[r for r in rows if start<=r[datefield]<end];stars=Counter(int(r['rating']) for r in selected);volume=len(selected)
   periods[source+'_'+label]={'volume':volume or None,'average_rating':sum(int(r['rating']) for r in selected)/volume if volume else None,'one_two_percentage':100*(stars[1]+stars[2])/volume if volume else None,'four_five_percentage':100*(stars[4]+stars[5])/volume if volume else None,'date_basis':datefield,'causality_claimed':False}
 with sqlite3.connect(f'file:{(unified/"unified_v2.sqlite").resolve()}?mode=ro',uri=True) as con:
  checks['sql_grain_counts_match']=con.execute('SELECT * FROM source_grain_counts').fetchone()==(len(n),len(w),None)
  checks['native_join_no_multiplication']=con.execute('SELECT COUNT(*) FROM canonical_review LEFT JOIN review_destination USING(canonical_review_key)').fetchone()[0]==len(n)
  checks['destination_left_join_retains_all']=con.execute('SELECT COUNT(*) FROM review_destination LEFT JOIN canonical_review USING(canonical_review_key)').fetchone()[0]==len(w)
 if not all(checks.values()):raise ValueError('unified acceptance check failed')
 return {'checks':checks,'native_rows_verified':len(n),'network_rows_verified':len(w),'source_products':len(products),'canonical_customer_review_count':None,'network_products_with_upc_candidates':sum(bool(v) for v in links.values()),'network_products_with_multiple_native_upc_candidates':sum(len(v)>1 for v in links.values()),'unique_upc_product_candidate_pairs':len({(r['native_source_product_key'],r['network_source_product_key']) for r in upcs}),'matching_calendar_rating_upc_weak_review_pairs':len(weak),'weak_date_comparison_meaning':'native UI Posted versus network CSV Submission; not equivalent or identity approval','periods':periods,'bundle_manifest_sha256':sha256(unified/'manifest.json'),'production_write_executed':False}
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--unified',type=Path,required=True);p.add_argument('--native',type=Path,required=True);p.add_argument('--network',type=Path,required=True);p.add_argument('--report',type=Path,required=True);a=p.parse_args();r=qa(a.unified,a.native,a.network);a.report.write_text(json.dumps(r,sort_keys=True,indent=2)+'\n');print(json.dumps(r['checks']))
