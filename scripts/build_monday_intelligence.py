#!/usr/bin/env python3
"""Local, deterministic analysis of the quarantined native review cohort."""
from __future__ import annotations
import argparse
import collections
import csv
import hashlib
import json
import re
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / 'data/raw/unified_v2_integration/full_v2_2026-10-03'
PRIVATE = ROOT / 'data/raw/monday_intelligence_2026-10-03'
PUBLIC = ROOT / 'exports/monday_intelligence_2026-10-03.json'
EXPECTED = 4450
THEMES = {
 'nuisance_false_alarm': r'\b(?:false alarms?|false alerts?|nuisance alarms?|overly sensitive|too sensitive|goes off for no reason|went off for no reason|going off for no reason|random(?:ly)? goes off|unexpected(?:ly)? goes off)\b',
 'install_setup': r'\b(?:install(?:ed|ation|ing)?|mount(?:ed|ing)?|wir(?:e|ing)|setup|set up|pair(?:ed|ing)?)\b',
 'battery_chirping': r'\b(?:batter(?:y|ies)|chirp(?:s|ing|ed)?|beep(?:s|ing|ed)?|low battery)\b',
 'connectivity': r'\b(?:connect(?:ion|ivity|ed|ing)?|wi-?fi|app|bluetooth|network|offline|pair(?:ing|ed)?)\b',
 'replacement': r'\b(?:replac(?:e|ed|ement|ing)|return(?:ed|ing)?|refund|exchange|warranty)\b',
 'reliability': r'\b(?:reliab(?:le|ility)|fail(?:ed|ure|s|ing)?|defect(?:ive)?|malfunction|stopp?ed working|doesn.t work|didn.t work|not work|broken)\b',
 'ease_of_use': r'\b(?:easy|simple|convenient|difficult|hard to use|user friendly|straightforward)\b',
 'instructions': r'\b(?:instruction(?:s)?|manual|directions|documentation)\b',
 'support': r'\b(?:customer service|customer support|support team|help desk|called kidde|contacted kidde)\b',
 'longevity': r'\b(?:last(?:ed|ing|s)?|lifespan|life span|years? later|months? later|after (?:a|one|two|three|four|five|six|seven|eight|nine|ten|\d+) (?:years?|months?)|expired|expiration)\b',
}
COMPILED = {k:re.compile(v,re.I) for k,v in THEMES.items()}
CONCEPT_TO_GROUP = {
 'nuisance alarms':'nuisance_false_alarm','false alarms':'nuisance_false_alarm',
 'installation':'install_setup','setup':'install_setup',
 'battery':'battery_chirping','chirping':'battery_chirping',
 'connectivity':'connectivity','replacement':'replacement','reliability':'reliability',
 'ease of use':'ease_of_use','instructions':'instructions','support':'support','longevity':'longevity',
}


CONCEPT_RULES = {
 'nuisance alarms':r'\b(?:nuisance alarms?|overly sensitive|too sensitive|goes off for no reason|went off for no reason|going off for no reason|random(?:ly)? goes off|unexpected(?:ly)? goes off)\b',
 'false alarms':r'\b(?:false alarms?|false alerts?)\b',
 'installation':r'\b(?:install(?:ed|ation|ing)?|mount(?:ed|ing)?|wir(?:e|ing))\b',
 'setup':r'\b(?:setup|set up|pair(?:ed|ing)?)\b',
 'battery':r'\b(?:batter(?:y|ies)|low battery)\b',
 'chirping':r'\b(?:chirp(?:s|ing|ed)?|beep(?:s|ing|ed)?)\b',
 'connectivity':THEMES['connectivity'],'replacement':THEMES['replacement'],
 'reliability':THEMES['reliability'],'ease of use':THEMES['ease_of_use'],
 'instructions':THEMES['instructions'],'support':THEMES['support'],'longevity':THEMES['longevity'],
}
CONCEPT_PATTERNS = {k:re.compile(v,re.I) for k,v in CONCEPT_RULES.items()}

def sha(path): return hashlib.sha256(path.read_bytes()).hexdigest()
def pct(n,d): return round(100*n/d,4) if d else None
def avg(n,d): return round(n/d,4) if d else None

def summary(rows):
 c=collections.Counter(int(r['rating']) for r in rows)
 n=len(rows)
 return {'n':n,'rating_sum':sum(k*v for k,v in c.items()),'average_rating':avg(sum(k*v for k,v in c.items()),n),'stars':{str(k):c[k] for k in range(1,6)},'star_share_pct':{str(k):pct(c[k],n) for k in range(1,6)},'one_two_star_n':c[1]+c[2],'one_two_star_pct':pct(c[1]+c[2],n),'four_five_star_n':c[4]+c[5],'four_five_star_pct':pct(c[4]+c[5],n)}

def load(source=SOURCE):
 manifest=json.loads((source/'manifest.json').read_text())
 path=source/'CanonicalReview.csv'
 if sha(path)!=manifest['files_sha256']['CanonicalReview.csv']: raise ValueError('source CSV hash mismatch')
 with path.open(newline='',encoding='utf-8-sig') as f: rows=list(csv.DictReader(f))
 if len(rows)!=EXPECTED or len({r['external_review_id'] for r in rows})!=EXPECTED: raise ValueError('cohort count or identity mismatch')
 if any(r['source_name']!='bazaarvoice_native_ui' or r['destination_instance']!='kidde_native' or r['review_submitted_at'] or r['model_mapping_approved']!='0' or r['submitted_date_verified']!='0' for r in rows): raise ValueError('cohort governance drift')
 if any(not 1<=int(r['rating'])<=5 for r in rows): raise ValueError('invalid rating')
 if any(not date(2024,1,1)<=date.fromisoformat(r['ui_displayed_posted_date'])<=date(2026,10,3) for r in rows): raise ValueError('invalid Posted proxy date')
 return rows,manifest,sha(path)

def period(r): return 'jan_aug_2024' if r['ui_displayed_posted_date']<'2024-09-01' else 'sep_2024_present'
def month(r): return r['ui_displayed_posted_date'][:7]
def tags(r):
 text=(r['review_title']+' '+r['review_text']).lower()
 return [k for k,pattern in COMPILED.items() if pattern.search(text)]

def write_csv(path,fieldnames,rows):
 path.parent.mkdir(parents=True,exist_ok=True)
 with path.open('w',newline='',encoding='utf-8') as f:
  w=csv.DictWriter(f,fieldnames=fieldnames);w.writeheader();w.writerows(rows)

def build(rows,source_hash):
 overall=summary(rows)
 by_period={p:[r for r in rows if period(r)==p] for p in ['jan_aug_2024','sep_2024_present']}
 monthly=[]
 for m in sorted({month(r) for r in rows}):
  s=summary([r for r in rows if month(r)==m]);monthly.append({'month':m,**s})
 periods={p:{**summary(v),'observed_months':len({month(r) for r in v}),'calendar_months_in_window':8 if p=='jan_aug_2024' else 25,'reviews_per_calendar_month':avg(len(v),8 if p=='jan_aug_2024' else 25)} for p,v in by_period.items()}
 product_groups=collections.defaultdict(list)
 for r in rows: product_groups[r['source_product_id']].append(r)
 products=[]
 for pid,rr in product_groups.items():
  pre=[r for r in rr if period(r)=='jan_aug_2024'];post=[r for r in rr if period(r)=='sep_2024_present']
  a,b=summary(pre),summary(post)
  products.append({'source_product_id':pid,'all':summary(rr),'pre':a,'post':b,'rating_delta_post_minus_pre':round(b['average_rating']-a['average_rating'],4) if pre and post else None,'volume_per_calendar_month_pre':avg(len(pre),8),'volume_per_calendar_month_post':avg(len(post),25),'volume_rate_ratio_post_over_pre':round((len(post)/25)/(len(pre)/8),4) if pre else None,'comparison_eligible':len(pre)>=20 and len(post)>=20})
 products.sort(key=lambda x:(-x['all']['n'],x['source_product_id']))
 theme_rows=[]; evidence=[]
 for r in rows:
  matched=tags(r)
  for t in matched:
   theme_rows.append({'theme':t,'period':period(r),'rating':int(r['rating']),'product_id':r['source_product_id']})
   evidence.append({'theme':t,'external_review_id':r['external_review_id'],'source_product_id':r['source_product_id'],'rating':r['rating'],'ui_posted_proxy':r['ui_displayed_posted_date'],'moderation_status':r['source_moderation_status'],'review_title':r['review_title'],'review_text':r['review_text']})
 themes=[]
 for t in THEMES:
  hits=[x for x in theme_rows if x['theme']==t]
  themes.append({'theme':t,'term_match_review_n':len(hits),'term_match_review_pct':pct(len(hits),len(rows)),'average_review_rating':summary(hits)['average_rating'],'one_two_star_n':sum(x['rating']<=2 for x in hits),'four_five_star_n':sum(x['rating']>=4 for x in hits),'periods':{p:sum(x['period']==p for x in hits) for p in by_period},'measurement':'unvalidated multi-label lexical candidate'})
 # Presenter lists remain candidates until source and text context are adjudicated.
 positive=[{'finding_id':'positive:'+p['source_product_id'],'source_product_id':p['source_product_id'],**p['all'],'classification':'high-volume positive rating candidate'} for p in products if p['all']['n']>=50 and p['all']['average_rating']>=4]
 positive.sort(key=lambda x:(-x['four_five_star_n'],-x['n'],x['source_product_id']))
 negative=[{'finding_id':'negative:'+p['source_product_id'],'source_product_id':p['source_product_id'],**p['all'],'classification':'high-volume negative rating candidate'} for p in products if p['all']['n']>=50 and p['all']['average_rating']<=1.5]
 negative.sort(key=lambda x:(-x['one_two_star_n'],-x['n'],x['source_product_id']))
 theme_by_review={r['external_review_id']:set(tags(r)) for r in rows}
 def quarter(r):
  d=date.fromisoformat(r['ui_displayed_posted_date']);return f'{d.year}-Q{(d.month-1)//3+1}'
 persistent=[];emerging=[]
 for t in THEMES:
  hits=[r for r in rows if t in theme_by_review[r['external_review_id']]]
  low=[r for r in hits if int(r['rating'])<=2]
  quarters=sorted({quarter(r) for r in low})
  pre=sum(period(r)=='jan_aug_2024' for r in hits);post=len(hits)-pre
  pre_share=pct(pre,len(by_period['jan_aug_2024']));post_share=pct(post,len(by_period['sep_2024_present']))
  if len(quarters)>=8 and len(low)>=100:
   persistent.append({'finding_id':'persistent:'+t,'theme_group':t,'low_star_term_match_n':len(low),'quarters_with_low_star_matches':len(quarters),'observed_quarters':quarters,'classification':'persistent low-star lexical candidate'})
  if post>=30 and post_share-pre_share>=5:
   emerging.append({'finding_id':'emerging:'+t,'theme_group':t,'pre_term_match_n':pre,'post_term_match_n':post,'pre_share_pct':pre_share,'post_share_pct':post_share,'share_change_points':round(post_share-pre_share,4),'classification':'increased later-period lexical share candidate'})
 persistent.sort(key=lambda x:(-x['low_star_term_match_n'],x['theme_group']))
 emerging.sort(key=lambda x:(-x['share_change_points'],x['theme_group']))
 eligible=[p for p in products if p['comparison_eligible']]
 early_n=sum(p['pre']['n'] for p in eligible)
 fixed_mix={'eligible_source_product_ids':len(eligible),'early_review_n':early_n,'late_review_n':sum(p['post']['n'] for p in eligible),'early_rating_mean':avg(sum(p['pre']['rating_sum'] for p in eligible),early_n),'late_rating_mean_at_early_product_weights':round(sum(p['pre']['n']/early_n*p['post']['rating_sum']/p['post']['n'] for p in eligible),4),'scope':'14 IDs with >=20 reviews in each period; early Product ID weights fixed; review selection within IDs remains uncontrolled'}
 presenter={'top_positive':positive,'top_negative':negative,'persistent':persistent,'emerging':emerging,'status':'candidate; product lists use ratings, theme lists use lexical matches and ratings, neither validates theme meaning'}
 concepts=[]
 for concept,pattern in CONCEPT_PATTERNS.items():
  hits=[r for r in rows if pattern.search(r['review_title']+' '+r['review_text'])]
  concepts.append({'finding_id':'concept:'+concept,'concept':concept,'theme_group':CONCEPT_TO_GROUP[concept],'term_match_review_n':len(hits),'term_match_review_pct':pct(len(hits),len(rows)),'average_review_rating':summary(hits)['average_rating'],'one_two_star_n':sum(int(r['rating'])<=2 for r in hits),'four_five_star_n':sum(int(r['rating'])>=4 for r in hits),'jan_aug_2024_n':sum(period(r)=='jan_aug_2024' for r in hits),'sep_2024_present_n':sum(period(r)=='sep_2024_present' for r in hits),'jan_aug_2024_review_share_pct':pct(sum(period(r)=='jan_aug_2024' for r in hits),len(by_period['jan_aug_2024'])),'sep_2024_present_review_share_pct':pct(sum(period(r)=='sep_2024_present' for r in hits),len(by_period['sep_2024_present'])),'jan_aug_2024_per_calendar_month':avg(sum(period(r)=='jan_aug_2024' for r in hits),8),'sep_2024_present_per_calendar_month':avg(sum(period(r)=='sep_2024_present' for r in hits),25),'top_source_product_ids':[{'source_product_id':pid,'term_match_review_n':n} for pid,n in collections.Counter(r['source_product_id'] for r in hits).most_common(3)],'context_status':'unvalidated; star bands are review-level context only','product_identity_status':'source Product IDs; model mappings unapproved','measurement':'unvalidated lexical candidate; concepts overlap'})
 moderation=dict(collections.Counter(r['source_moderation_status'] for r in rows))
 result={'schema_version':1,'source':{'cohort':'native UI submission-filter Jan 2024 to present','source_csv_sha256':source_hash,'review_count':len(rows),'distinct_native_source_ids':len({r['external_review_id'] for r in rows}),'date_axis':'UI displayed Posted date proxy, not verified individual Review Submission Date','moderation_status':moderation,'inclusion':'all source candidates including rejected and pending; not public-visibility estimate','canonical_status':'candidate quarantined; not all-source canonical total'},'overall':overall,'periods':periods,'monthly':monthly,'products':products,'themes':themes,'requested_concepts':concepts,'concept_rules':CONCEPT_RULES,'requested_concept_to_theme_group':CONCEPT_TO_GROUP,'presenter_candidates':presenter,'fixed_product_mix_diagnostic':fixed_mix,'theme_rules':THEMES,'methods':{'product_comparison_min_n_each_period':20,'period_volume_denominators_calendar_months':{'jan_aug_2024':8,'sep_2024_present':25},'period_volume_note':'25 calendar months from Sep 2024 through Sep 2026; use rate descriptively and verify exposure/source coverage before inferring demand.','theme_note':'Case-insensitive term matching of title plus body; multiple themes per review. No negation, sentiment, context, product-feature, or semantic validation. Rating is review-level, not theme sentiment.','privacy':'Aggregate JSON contains source Product IDs only; raw review IDs and text remain in ignored local data/raw.'}}
 return result,evidence

def main():
 parser=argparse.ArgumentParser();parser.add_argument('--source',type=Path,default=SOURCE);parser.add_argument('--private',type=Path,default=PRIVATE);parser.add_argument('--public',type=Path,default=PUBLIC);args=parser.parse_args()
 rows,manifest,source_hash=load(args.source); result,evidence=build(rows,source_hash)
 args.private.mkdir(parents=True,exist_ok=True)
 write_csv(args.private/'monthly.csv',['month','n','rating_sum','average_rating','star_1_n','star_2_n','star_3_n','star_4_n','star_5_n','star_1_pct','star_2_pct','star_3_pct','star_4_pct','star_5_pct','one_two_star_n','one_two_star_pct','four_five_star_n','four_five_star_pct'],[{**{k:v for k,v in m.items() if k in ['month','n','rating_sum','average_rating','one_two_star_n','one_two_star_pct','four_five_star_n','four_five_star_pct']},**{'star_'+str(i)+'_n':m['stars'][str(i)] for i in range(1,6)},**{'star_'+str(i)+'_pct':m['star_share_pct'][str(i)] for i in range(1,6)}} for m in result['monthly']])
 write_csv(args.private/'product_period.csv',['source_product_id','period','n','average_rating','one_two_star_n','one_two_star_pct','four_five_star_n','four_five_star_pct','volume_per_calendar_month'],[{'source_product_id':p['source_product_id'],'period':period,**{k:v for k,v in p[period].items() if k in ['n','average_rating','one_two_star_n','one_two_star_pct','four_five_star_n','four_five_star_pct']},'volume_per_calendar_month':p['volume_per_calendar_month_pre' if period=='pre' else 'volume_per_calendar_month_post']} for p in result['products'] for period in ['pre','post']])
 write_csv(args.private/'theme_lexical_evidence.csv',['theme','external_review_id','source_product_id','rating','ui_posted_proxy','moderation_status','review_title','review_text'],evidence)
 write_csv(args.private/'theme_summary.csv',['theme','term_match_review_n','term_match_review_pct','average_review_rating','one_two_star_n','four_five_star_n','jan_aug_2024','sep_2024_present'],[{**{k:v for k,v in t.items() if k not in ('periods','measurement')},**t['periods']} for t in result['themes']])
 write_csv(args.private/'requested_concepts.csv',['finding_id','concept','theme_group','term_match_review_n','term_match_review_pct','average_review_rating','one_two_star_n','four_five_star_n','jan_aug_2024_n','sep_2024_present_n','jan_aug_2024_review_share_pct','sep_2024_present_review_share_pct','jan_aug_2024_per_calendar_month','sep_2024_present_per_calendar_month','top_source_product_ids','context_status','product_identity_status','measurement'],[{**c,'top_source_product_ids':json.dumps(c['top_source_product_ids'])} for c in result['requested_concepts']])
 # Local presenter tables and an explicit finding-to-review lookup. No raw text enters public JSON.
 for name in ['top_positive','top_negative','persistent','emerging']:
  items=result['presenter_candidates'][name]
  fields=list(items[0]) if items else ['finding_id']
  write_csv(args.private/(name+'.csv'),fields,[{k:(json.dumps(v,sort_keys=True) if isinstance(v,(dict,list)) else v) for k,v in item.items()} for item in items])
 lookup=[]
 def pick_examples(candidates):
  ordered=sorted(candidates,key=lambda r:(r['ui_displayed_posted_date'],r['external_review_id']))
  if not ordered:return []
  low=[r for r in ordered if int(r['rating'])<=2]
  high=[r for r in ordered if int(r['rating'])>=4]
  chosen=[low[0],low[-1],high[len(high)//2]] if low and high else [ordered[0],ordered[len(ordered)//2],ordered[-1]]
  return list({r['external_review_id']:r for r in chosen}.values())
 for name,items in result['presenter_candidates'].items():
  if not isinstance(items,list): continue
  for item in items:
   if name in ('top_positive','top_negative'):
    band=(4,5) if name=='top_positive' else (1,2)
    candidates=[r for r in rows if r['source_product_id']==item['source_product_id'] and int(r['rating']) in band]
   else:
    candidates=[r for r in rows if item['theme_group'] in tags(r) and (name!='persistent' or int(r['rating'])<=2)]
   for r in pick_examples(candidates):
    lookup.append({'finding_id':item['finding_id'],'example_role':'candidate_example_unvalidated_context','external_review_id':r['external_review_id'],'source_product_id':r['source_product_id'],'rating':r['rating'],'ui_posted_proxy':r['ui_displayed_posted_date'],'moderation_status':r['source_moderation_status'],'review_title':r['review_title'],'review_text':r['review_text']})
 for c in result['requested_concepts']:
  pattern=CONCEPT_PATTERNS[c['concept']]
  candidates=[r for r in rows if pattern.search(r['review_title']+' '+r['review_text'])]
  for r in pick_examples(candidates):
   lookup.append({'finding_id':c['finding_id'],'example_role':'candidate_example_unvalidated_context','external_review_id':r['external_review_id'],'source_product_id':r['source_product_id'],'rating':r['rating'],'ui_posted_proxy':r['ui_displayed_posted_date'],'moderation_status':r['source_moderation_status'],'review_title':r['review_title'],'review_text':r['review_text']})
 write_csv(args.private/'finding_evidence_lookup.csv',['finding_id','example_role','external_review_id','source_product_id','rating','ui_posted_proxy','moderation_status','review_title','review_text'],lookup)
 manual_path=args.private/'manual_context_spot_check.csv'
 manual_status={'present':manual_path.exists(),'scope':'purposive example interpretation only; does not validate prevalence'}
 if manual_path.exists():
  with manual_path.open(newline='',encoding='utf-8') as f:manual=list(csv.DictReader(f))
  source_by_id={r['external_review_id']:r for r in rows}
  concept_counts=collections.Counter()
  seen=set()
  for item in manual:
   key=(item['finding_id'],item['external_review_id'])
   if key in seen:raise ValueError('duplicate manual adjudication')
   seen.add(key)
   concept=item['finding_id'].removeprefix('concept:')
   source_row=source_by_id.get(item['external_review_id'])
   if not item['finding_id'].startswith('concept:') or concept not in CONCEPT_PATTERNS or source_row is None or source_row['rating']!=item['rating'] or not CONCEPT_PATTERNS[concept].search(source_row['review_title']+' '+source_row['review_text']):raise ValueError('manual adjudication no longer matches source or concept')
   concept_counts[concept]+=1
  if len(manual)!=26 or set(concept_counts)!=set(CONCEPT_PATTERNS) or any(n!=2 for n in concept_counts.values()):raise ValueError('manual adjudication scope drift')
  manual_status.update({'rows':len(manual),'concepts':len(concept_counts),'sha256':sha(manual_path),'all_source_ids_ratings_and_terms_verified':True})
 args.public.parent.mkdir(parents=True,exist_ok=True);args.public.write_text(json.dumps(result,indent=2,sort_keys=True)+'\n')
 private_manifest={'source_csv_sha256':source_hash,'public_json_sha256':sha(args.public),'manual_context_spot_check':manual_status,'private_csv_sha256':{p.name:sha(p) for p in sorted(args.private.glob('*.csv'))}}
 (args.private/'private_manifest.json').write_text(json.dumps(private_manifest,indent=2,sort_keys=True)+'\n')
 print(json.dumps({'rows':len(rows),'monthly':len(result['monthly']),'products':len(result['products']),'eligible_products':sum(p['comparison_eligible'] for p in result['products']),'theme_evidence_rows':len(evidence),'source_sha256':source_hash,'public_sha256':sha(args.public)},indent=2))
if __name__=='__main__':main()
