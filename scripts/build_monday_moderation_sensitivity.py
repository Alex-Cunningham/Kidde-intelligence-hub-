#!/usr/bin/env python3
"""Approved-only sensitivity, separate from the pinned all-status intelligence output."""
from __future__ import annotations
import hashlib
import json
from pathlib import Path
import build_monday_intelligence as base

ROOT=Path(__file__).resolve().parents[1]
BASELINE=ROOT/'exports/monday_intelligence_2026-10-03.json'
OUTPUT=ROOT/'exports/monday_moderation_sensitivity_2026-10-03.json'
BASELINE_SHA='331edebc55486883556c16ff1ed6da6440d2e202f9179f6a5db9cb7ae9672146'
PERIODS=['jan_aug_2024','sep_2024_present']

def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()
def diff(a,b):return round(a-b,4) if a is not None and b is not None else None

def metrics(rows):return base.summary(rows)
def rate(rows,pattern):
 n=sum(bool(pattern.search(r['review_title']+' '+r['review_text'])) for r in rows)
 return {'term_match_n':n,'review_share_pct':base.pct(n,len(rows))}

def build(rows,baseline):
 approved=[r for r in rows if r['source_moderation_status']=='Approved']
 excluded=[r for r in rows if r['source_moderation_status']!='Approved']
 if len(approved)!=4270 or len(excluded)!=180:raise ValueError('moderation population drift')
 if sum(r['source_moderation_status']=='Rejected' for r in excluded)!=179 or sum(r['source_moderation_status']=='Pending' for r in excluded)!=1:raise ValueError('moderation status drift')
 if metrics(rows)['rating_sum']!=baseline['overall']['rating_sum']:raise ValueError('baseline rating drift')
 periods={}
 for p in PERIODS:
  a=[r for r in rows if base.period(r)==p];b=[r for r in approved if base.period(r)==p];c=[r for r in excluded if base.period(r)==p]
  ma,mb,mc=map(metrics,(a,b,c))
  periods[p]={'all_statuses':ma,'approved_only':mb,'excluded_nonapproved':mc,'approved_minus_all_average_rating':diff(mb['average_rating'],ma['average_rating']),'approved_minus_all_one_two_star_share_points':diff(mb['one_two_star_pct'],ma['one_two_star_pct']),'approved_minus_all_four_five_star_share_points':diff(mb['four_five_star_pct'],ma['four_five_star_pct'])}
 gap_all=diff(periods[PERIODS[1]]['all_statuses']['average_rating'],periods[PERIODS[0]]['all_statuses']['average_rating'])
 gap_approved=diff(periods[PERIODS[1]]['approved_only']['average_rating'],periods[PERIODS[0]]['approved_only']['average_rating'])
 concepts=[];themes=[]
 for name,pattern in base.CONCEPT_PATTERNS.items():
  entry={'concept':name,'theme_group':base.CONCEPT_TO_GROUP[name]}
  for scope,pool in [('overall',rows),*[(p,[r for r in rows if base.period(r)==p]) for p in PERIODS]]:
   allowed=[r for r in pool if r['source_moderation_status']=='Approved']
   all_m=rate(pool,pattern);app_m=rate(allowed,pattern)
   entry[scope]={'all_statuses':all_m,'approved_only':app_m,'approved_minus_all_share_points':diff(app_m['review_share_pct'],all_m['review_share_pct'])}
  concepts.append(entry)
 for name,pattern in base.COMPILED.items():
  all_m=rate(rows,pattern);app_m=rate(approved,pattern)
  themes.append({'theme_group':name,'all_statuses':all_m,'approved_only':app_m,'approved_minus_all_share_points':diff(app_m['review_share_pct'],all_m['review_share_pct'])})
 monthly=[]
 for mo in sorted({base.month(r) for r in rows}):
  a=[r for r in rows if base.month(r)==mo];b=[r for r in approved if base.month(r)==mo]
  monthly.append({'ui_posted_proxy_month':mo,'all_statuses':metrics(a),'approved_only':metrics(b),'approved_minus_all_average_rating':diff(metrics(b)['average_rating'],metrics(a)['average_rating'])})
 return {'schema_version':1,'purpose':'moderation-status sensitivity of the user-designated 4450 native client-period cohort; not a population replacement','source_csv_sha256':baseline['source']['source_csv_sha256'],'baseline_public_json_sha256':BASELINE_SHA,'date_axis':'UI displayed Posted proxy; individual submission dates unverified','overall':{'all_statuses':metrics(rows),'approved_only':metrics(approved),'excluded_nonapproved':metrics(excluded),'excluded_status_counts':{'Rejected':179,'Pending':1},'approved_minus_all_average_rating':diff(metrics(approved)['average_rating'],metrics(rows)['average_rating']),'approved_minus_all_one_two_star_share_points':diff(metrics(approved)['one_two_star_pct'],metrics(rows)['one_two_star_pct'])},'periods':periods,'period_comparison':{'later_minus_earlier_average_all_statuses':gap_all,'later_minus_earlier_average_approved_only':gap_approved,'difference_in_period_gap_approved_minus_all':diff(gap_approved,gap_all),'interpretation':'descriptive only; different moderation mixes and review selection; no causal inference'},'requested_concepts':concepts,'theme_groups':themes,'monthly':monthly,'limitations':['All-status 4450 remains the user-designated client-period population; Approved-only is sensitivity analysis, not a changed default.','Lexical candidates are multi-label and unvalidated for meaning, polarity and product relevance.','Moderation status is observed at capture; its timing and relationship to public visibility are unverified.','Posted date is a proxy, not verified individual Review Submission Date.','Source Product IDs remain unmapped to approved models; network observations are excluded.']}

def main():
 if sha(BASELINE)!=BASELINE_SHA:raise ValueError('pinned baseline JSON hash mismatch')
 baseline=json.loads(BASELINE.read_text())
 rows,_,source_hash=base.load()
 if source_hash!=baseline['source']['source_csv_sha256']:raise ValueError('source hash differs from baseline')
 output=build(rows,baseline)
 OUTPUT.write_text(json.dumps(output,indent=2,sort_keys=True)+'\n')
 print(json.dumps({'all':output['overall']['all_statuses']['n'],'approved':output['overall']['approved_only']['n'],'excluded':output['overall']['excluded_nonapproved']['n'],'concepts':len(output['requested_concepts']),'months':len(output['monthly']),'output_sha256':sha(OUTPUT)},indent=2))
if __name__=='__main__':main()
