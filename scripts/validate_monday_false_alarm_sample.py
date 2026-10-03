#!/usr/bin/env python3
"""Verify a fixed simple-random sample and summarize single-pass, three-way labels."""
from __future__ import annotations
import collections
import csv
import hashlib
import json
import math
import random
from pathlib import Path
import build_monday_intelligence as base

ROOT=Path(__file__).resolve().parents[1]
PRIVATE=ROOT/'data/raw/monday_false_alarm_validation_2026-10-03'
PUBLIC=ROOT/'exports/monday_false_alarm_sample_validation_2026-10-03.json'
SEED=20261003
N=120
LABELS={'true_positive','false_positive','ambiguous'}

def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()
def read(path):
 with path.open(newline='',encoding='utf-8') as f:return list(csv.DictReader(f))
def wilson(success,total,z=1.959963984540054):
 p=success/total;den=1+z*z/total;center=(p+z*z/(2*total))/den
 half=z*math.sqrt(p*(1-p)/total+z*z/(4*total*total))/den
 return [round(100*(center-half),2),round(100*(center+half),2)]

def build(rows,sample,labels):
 pattern=base.CONCEPT_PATTERNS['false alarms']
 frame=sorted((r for r in rows if pattern.search(r['review_title']+' '+r['review_text'])),key=lambda r:r['external_review_id'])
 if len(frame)!=829:raise ValueError('false-alarm frame drift')
 expected=random.Random(SEED).sample(frame,N)
 if len(sample)!=N or len(labels)!=N:raise ValueError('sample/label count drift')
 expected_fields=['external_review_id','source_product_id','rating','ui_posted_proxy','moderation_status','review_title','review_text']
 for i,(actual,source) in enumerate(zip(sample,expected),1):
  want={'external_review_id':source['external_review_id'],'source_product_id':source['source_product_id'],'rating':source['rating'],'ui_posted_proxy':source['ui_displayed_posted_date'],'moderation_status':source['source_moderation_status'],'review_title':source['review_title'],'review_text':source['review_text']}
  if int(actual['sample_index'])!=i or any(actual[k]!=want[k] for k in expected_fields):raise ValueError(f'sample mismatch at index {i}')
 count=collections.Counter();by_rating=collections.defaultdict(collections.Counter)
 for i,(label,actual) in enumerate(zip(labels,sample),1):
  if int(label['sample_index'])!=i or label['external_review_id']!=actual['external_review_id'] or label['label'] not in LABELS or not label['reason'].strip():raise ValueError(f'label mismatch at index {i}')
  count[label['label']]+=1;by_rating[actual['rating']][label['label']]+=1
 true=count['true_positive'];false=count['false_positive'];amb=count['ambiguous'];determinate=true+false
 return {'schema_version':1,'population':'829 explicit false-alarm/false-alert lexical mentions in the 4450 native client-period cohort','source_csv_sha256':sha(base.SOURCE/'CanonicalReview.csv'),'sampling':{'method':'simple random sample without replacement from lexically matched frame sorted by Review ID','seed':SEED,'frame_n':len(frame),'sample_n':N,'sampling_fraction_pct':round(100*N/len(frame),2),'sample_review_ids_and_text':'private ignored data/raw only'},'annotation':{'rubric':{'true_positive':'Review text reports an experienced false or unexplained emergency alarm activation in the reviewed-device context.','false_positive':'Phrase describes explicit absence/reduction, feature claim, another person/device, a real alarm, or only a fault/chirp rather than a false emergency activation.','ambiguous':'Text does not establish actual experience or activation type, or reviewed-device attribution is unclear.'},'method':'single AI-assisted manual reading of all 120 full sampled title/body records; not independently adjudicated and not ground truth','counts':dict(count),'true_share_all_sample_pct':round(100*true/N,2),'true_or_ambiguous_share_all_sample_pct':round(100*(true+amb)/N,2),'determinate_precision_pct':round(100*true/determinate,2),'determinate_wilson_95_pct':wilson(true,determinate),'confidence_warning':'Wilson interval reflects random sampling conditional on these single-pass labels; it does not capture annotation error or ambiguity and is not a validated population prevalence interval.'},'sample_vs_frame':{'frame_star_counts':dict(sorted(collections.Counter(r['rating'] for r in frame).items())),'sample_star_counts':dict(sorted(collections.Counter(r['rating'] for r in sample).items())),'labels_by_star':{k:dict(v) for k,v in sorted(by_rating.items())},'frame_moderation_counts':dict(collections.Counter(r['source_moderation_status'] for r in frame)),'sample_moderation_counts':dict(collections.Counter(r['moderation_status'] for r in sample))},'limitations':['This estimates precision among explicit lexical matches, not recall or prevalence across all 4450 reviews.','One AI-assisted annotation pass is provisional; independent blind adjudication is required before client-facing validated-theme claims.','Review statements are reported experience, not independently verified device behavior.','Sampled Review IDs/text and label rationales remain in ignored private files.','Source Posted dates are proxies; product identity and moderation-public visibility remain governed separately.']}

def main():
 rows,_,_=base.load();sample=read(PRIVATE/'sample_120.csv');labels=read(PRIVATE/'labels_120.csv')
 out=build(rows,sample,labels)
 independent_path=PRIVATE/'independent_labels_1_30.csv'
 if independent_path.exists():
  independent=read(independent_path)
  if len(independent)!=30:raise ValueError('independent subset size drift')
  counts=collections.Counter();disagreements=[]
  for i,item in enumerate(independent,1):
   if int(item['sample_index'])!=i or item['label'] not in LABELS:raise ValueError('independent subset identity/label mismatch')
   counts[item['label']]+=1
   if item['label']!=labels[i-1]['label']:
    disagreements.append({'sample_index':i,'first_label':labels[i-1]['label'],'second_label':item['label'],'second_rationale_code':item['rationale_code']})
  out['independent_review']={'scope':'blind second AI-assisted labeling of first 30 sampled reviews; no human ground truth','subset_n':30,'first_counts':dict(collections.Counter(item['label'] for item in labels[:30])),'second_counts':dict(counts),'exact_agreement_n':30-len(disagreements),'exact_agreement_pct':round(100*(30-len(disagreements))/30,2),'disagreements':disagreements,'adjudication_status':'pending; do not promote sample labels to validated population count'}
 PUBLIC.write_text(json.dumps(out,indent=2,sort_keys=True)+'\n')
 manifest={'source_csv_sha256':out['source_csv_sha256'],'sample_csv_sha256':sha(PRIVATE/'sample_120.csv'),'labels_csv_sha256':sha(PRIVATE/'labels_120.csv'),'aggregate_json_sha256':sha(PUBLIC),'sample_n':N,'frame_n':829,'annotation_status':'two_AI_assisted_passes_on_first_30_disagreements_pending','independent_labels_csv_sha256':sha(independent_path) if independent_path.exists() else None}
 (PRIVATE/'manifest.json').write_text(json.dumps(manifest,indent=2,sort_keys=True)+'\n')
 print(json.dumps({'labels':out['annotation']['counts'],'aggregate_sha256':sha(PUBLIC),'manifest_sha256':sha(PRIVATE/'manifest.json')},indent=2))
if __name__=='__main__':main()
