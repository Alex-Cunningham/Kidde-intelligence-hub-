"""Unified local source-review and destination evidence, without unverified identity merges."""
from __future__ import annotations
import csv,hashlib,html,json,re,sqlite3,unicodedata
from collections import Counter,defaultdict
from datetime import date
from pathlib import Path
from src.processing.bazaarvoice_staging.stage import sha256,_row_hash,csv_rows,verify
from src.processing.bazaarvoice_staging.v2_integration import write_csv


def read_csv(path):
 with path.open(encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f))
def normalized_body(value):return ' '.join(unicodedata.normalize('NFKC',html.unescape(value or '')).casefold().split())
def upc_tokens(value):return set(re.findall(r'(?<!\d)\d{12,14}(?!\d)',value or ''))
def verify_bundle(path):
 manifest=json.loads((path/'manifest.json').read_text())
 if not all(sha256(path/name)==digest for name,digest in manifest['files_sha256'].items()):raise ValueError('input bundle seal changed')
 return manifest

def cross_source_audit(native,network):
 def index(rows,key):
  result=defaultdict(list)
  for r in rows:
   value=key(r)
   if value is not None:result[value].append(r)
  return result
 nids=index(native,lambda r:r['external_review_id']);wids=index(network,lambda r:r['external_review_id'])
 exact=lambda r:(r['review_title'],r['review_text'],r['rating']) if r['review_text'] else None
 body=lambda r:(normalized_body(r['review_text']),r['rating']) if normalized_body(r['review_text']) else None
 ne=index(native,exact);we=index(network,exact);nb=index(native,body);wb=index(network,body)
 pairs=[]
 for signal,a,b in [('exact_review_id',nids,wids),('exact_title_body_rating',ne,we),('normalized_body_rating',nb,wb)]:
  for value in a.keys()&b.keys():
   for left in a[value]:
    for right in b[value]:pairs.append({'native_review_key':left['review_key'],'destination_observation_key':right['review_key'],'signal':signal,'approval_status':'candidate_only_not_merged'})
 duplicate_groups=[{'normalized_body_rating_sha256':hashlib.sha256(json.dumps(key).encode()).hexdigest(),'destination_observation_keys':[r['review_key'] for r in rows],'observation_count':len(rows),'destinations':sorted({r['destination_instance'] for r in rows}),'status':'unresolved_repeated_content_not_identity_proof'} for key,rows in wb.items() if len(rows)>1]
 return {'native_source_review_ids':len(nids),'network_destination_observations':len(network),'network_distinct_source_review_ids':len(wids),'cross_exact_review_id_keys':len(nids.keys()&wids.keys()),'cross_exact_title_body_rating_keys':len(ne.keys()&we.keys()),'cross_normalized_body_rating_keys':len(nb.keys()&wb.keys()),'network_exact_content_groups_repeated':sum(len(v)>1 for v in we.values()),'network_normalized_content_groups_repeated':len(duplicate_groups),'network_normalized_repeated_content_rows':sum(g['observation_count'] for g in duplicate_groups),'canonical_customer_review_count':None,'all_sources_distinct_customer_review_count_proven':False},pairs,duplicate_groups

def integrate_rows(native,network):
 if len({r['review_key'] for r in native})!=len(native) or len({r['review_key'] for r in network})!=len(network):raise ValueError('duplicate source grain')
 if len({r['external_review_id'] for r in native})!=len(native):raise ValueError('duplicate native source Review ID')
 if len({(r['destination_instance'],r['external_review_id']) for r in network})!=len(network):raise ValueError('duplicate destination identity')
 if any(r.get('review_submitted_at') or r.get('review_date') or r.get('review_published_at') or r.get('model_id') or r.get('generation') for r in native):raise ValueError('unsupported native submission/model approval')
 canonical=[{**r,'canonical_review_key':r['review_key'],'canonical_identity_scope':'native_source_candidate_only','cross_source_identity_verified':False} for r in native]
 destinations=[{**r,'destination_observation_key':r['review_key'],'canonical_review_key':None,'canonical_link_status':'unresolved_no_approved_link','is_canonical_review_count_eligible':False} for r in network]
 # No overlap heuristic can populate the nullable link. A separately governed approval is required.
 return canonical,destinations

def build(native_bundle,network_bundle,catalog_path,output):
 if output.exists():raise FileExistsError('immutable unified bundle already exists')
 nm=verify_bundle(native_bundle);wm=verify_bundle(network_bundle)
 native=read_csv(native_bundle/'ReviewExplorer.csv');network=read_csv(network_bundle/'NetworkReviewExplorer.csv')
 canonical,destinations=integrate_rows(native,network);audit,pairs,duplicate_groups=cross_source_audit(native,network)
 catalog_manifest=catalog_path.parent.parent/'manifest.json'
 if sha256(catalog_manifest)!=nm['product_manifest_sha256']:raise ValueError('catalog manifest not bound to native source bundle')
 cm=json.loads(catalog_manifest.read_text())
 if sha256(catalog_path)!=cm['catalog']['sha256']:raise ValueError('source catalog hash changed')
 catalog_rows=csv_rows(catalog_path)[1];catalog={r['Product ID']:r for r in catalog_rows}
 if len(catalog)!=len(catalog_rows):raise ValueError('ambiguous source catalog')
 product_values={};native_upcs=defaultdict(set);network_upcs=defaultdict(set);cache={};verified_runs=set();evidence_count=0
 for r in canonical:
  product=catalog.get(r['source_product_id'])
  if product is None:raise ValueError('native source product missing from supplied catalog')
  key=r['source_product_key'];product_values[key]={'source_product_key':key,'source_kind':'native','destination_instance':'kidde_native','source_product_id':r['source_product_id'],'source_brand':r['source_brand'],'source_product_class':r['source_product_class'],'model_id':None,'generation':None,'identity_approval':'source_only_v2_mapping_unapproved'}
  for upc in upc_tokens(product.get('UPC')):native_upcs[upc].add(key)
 for r in destinations:
  rating=int(r['rating'])
  if rating not in range(1,6):raise ValueError('invalid discrete network rating')
  product_key=r['source_product_key'];values={'source_product_key':product_key,'source_kind':'network','destination_instance':r['destination_instance'],'source_product_id':r['source_product_id'],'source_brand':None,'source_product_class':None,'model_id':None,'generation':None,'identity_approval':'destination_product_only_unmapped'}
  if product_key in product_values and product_values[product_key]!=values:raise ValueError('source product key collision')
  product_values[product_key]=values
  for link in json.loads(r['evidence_lineage_json']):
   run=Path(link['run_dir'])
   if run not in verified_runs:
    if not verify(run):raise ValueError('source stage seal invalid')
    verified_runs.add(run)
   if sha256(run/'manifest.json')!=link['manifest_sha256']:raise ValueError('lineage manifest changed')
   path=run/link['raw_relative_path']
   if path not in cache:
    if sha256(path)!=link['raw_file_sha256']:raise ValueError('raw source hash changed')
    cache[path]=csv_rows(path)[1]
   raw=cache[path][link['csv_record_number']-2]
   if _row_hash(raw)!=link['record_sha256']:raise ValueError('raw source row changed')
   for key,field in [('external_review_id','Review ID'),('destination_instance','Network Destination (Destination Instance)'),('source_product_id','Product ID'),('review_text','Review Text'),('review_title','Review Title'),('review_submission_raw','Review Submission Date'),('review_first_moderated_raw','Review First Moderated Date')]:
    if r[key]!=raw[field]:raise ValueError('destination fact differs from original evidence')
   for upc in upc_tokens(raw.get('UPC')):network_upcs[upc].add(product_key)
   evidence_count+=1
 product_candidates=[{'native_source_product_key':n,'network_source_product_key':w,'upc_token':upc,'status':'exact_source_token_candidate_not_approved','review_identity_inferred':False} for upc in sorted(native_upcs.keys()&network_upcs.keys()) for n in sorted(native_upcs[upc]) for w in sorted(network_upcs[upc])]
 audit.update(exact_upc_token_intersection=len(native_upcs.keys()&network_upcs.keys()),native_upc_tokens=len(native_upcs),network_upc_tokens=len(network_upcs),product_upc_candidate_rows=len(product_candidates),cross_product_id_string_intersection=len({r['source_product_id'] for r in native}&{r['source_product_id'] for r in network}))
 output.mkdir(parents=True)
 write_csv(output/'CanonicalReview.csv',canonical);write_csv(output/'ReviewDestination.csv',destinations);write_csv(output/'SourceProduct.csv',list(product_values.values()))
 write_csv(output/'ReviewLinkCandidates.csv',pairs,fields=['native_review_key','destination_observation_key','signal','approval_status'])
 write_csv(output/'ProductUPCCandidates.csv',product_candidates,fields=['native_source_product_key','network_source_product_key','upc_token','status','review_identity_inferred'])
 (output/'RepeatedNetworkContent.json').write_text(json.dumps(duplicate_groups,indent=2)+'\n')
 for source,target in [(native_bundle/'Date.csv','NativeDate.csv'),(network_bundle/'NetworkDate.csv','NetworkDate.csv'),(native_bundle/'MonthlyTrend.csv','NativeMonthlyTrend.csv'),(network_bundle/'NetworkMonthlyTrend.csv','NetworkMonthlyTrend.csv')]: (output/target).write_bytes(source.read_bytes())
 coverage=[{'scope':'Native source review candidates','observed_count':len(canonical),'canonical_customer_count':None,'complete':False,'date_basis':'UI displayed Posted; submission date unknown'}, {'scope':'Network destination observations','observed_count':len(destinations),'canonical_customer_count':None,'complete':False,'date_basis':'CSV Review Submission Date; timezone unknown'}, {'scope':'All-source canonical customer reviews','observed_count':None,'canonical_customer_count':None,'complete':False,'date_basis':'Unresolved cross-source syndication'}, {'scope':'Amazon row evidence','observed_count':None,'canonical_customer_count':None,'complete':False,'date_basis':'Unavailable'}]
 write_csv(output/'Coverage.csv',coverage)
 con=sqlite3.connect(output/'unified_v2.sqlite')
 con.execute('PRAGMA foreign_keys=ON')
 con.execute('CREATE TABLE canonical_review(canonical_review_key TEXT PRIMARY KEY,source_review_id TEXT UNIQUE NOT NULL,rating INTEGER NOT NULL CHECK(rating BETWEEN 1 AND 5),review_submitted_at TEXT CHECK(review_submitted_at IS NULL),ui_displayed_posted_date TEXT NOT NULL,payload_json TEXT NOT NULL)')
 con.execute('CREATE TABLE review_destination(destination_observation_key TEXT PRIMARY KEY,canonical_review_key TEXT REFERENCES canonical_review(canonical_review_key),source_review_id TEXT NOT NULL,destination_instance TEXT NOT NULL,rating INTEGER NOT NULL CHECK(rating BETWEEN 1 AND 5),review_submission_date TEXT NOT NULL,payload_json TEXT NOT NULL,UNIQUE(destination_instance,source_review_id))')
 con.executemany('INSERT INTO canonical_review VALUES(?,?,?,?,?,?)',[(r['canonical_review_key'],r['external_review_id'],int(r['rating']),None,r['ui_displayed_posted_date'],json.dumps(r)) for r in canonical])
 con.executemany('INSERT INTO review_destination VALUES(?,?,?,?,?,?,?)',[(r['destination_observation_key'],None,r['external_review_id'],r['destination_instance'],int(r['rating']),r['review_submission_date'],json.dumps(r)) for r in destinations])
 con.execute('CREATE VIEW source_grain_counts AS SELECT (SELECT COUNT(*) FROM canonical_review) AS native_source_review_candidates,(SELECT COUNT(*) FROM review_destination) AS network_destination_observations,NULL AS canonical_customer_review_count')
 if con.execute('SELECT COUNT(*) FROM canonical_review LEFT JOIN review_destination USING(canonical_review_key)').fetchone()[0]!=len(canonical):raise ValueError('unexpected review join multiplication')
 con.commit();con.close()
 model={'tables':['CanonicalReview','ReviewDestination','SourceProduct','NativeDate','NetworkDate','Coverage'],'relationships':[{'from':'NativeDate.date','to':'CanonicalReview.ui_displayed_posted_date','cardinality':'one_to_many','filter_direction':'single'},{'from':'NetworkDate.date','to':'ReviewDestination.review_submission_date','cardinality':'one_to_many','filter_direction':'single'},{'from':'SourceProduct.source_product_key','to':'CanonicalReview.source_product_key','cardinality':'one_to_many','filter_direction':'single'},{'from':'SourceProduct.source_product_key','to':'ReviewDestination.source_product_key','cardinality':'one_to_many','filter_direction':'single'}],'unresolved_bridge':'ReviewDestination.canonical_review_key is null. No active canonical/destination relationship until approved links exist.','prohibited_measure':'Never sum native source review candidates and destination observations as unique customer reviews','disabled_dimensions':['approved_model','generation'],'date_basis_separation':True}
 (output/'semantic_model.json').write_text(json.dumps(model,indent=2)+'\n')
 measures='''Canonical Customer Review Count = BLANK()
Native Source Review Volume = IF(COUNTROWS(CanonicalReview)=0,BLANK(),DISTINCTCOUNT(CanonicalReview[canonical_review_key]))
Network Destination Volume = IF(COUNTROWS(ReviewDestination)=0,BLANK(),DISTINCTCOUNT(ReviewDestination[destination_observation_key]))
Native Average Rating = AVERAGE(CanonicalReview[rating])
Network Average Rating = AVERAGE(ReviewDestination[rating])
'''
 for prefix,table in [('Native','CanonicalReview'),('Network','ReviewDestination')]:
  for title,predicate in [('1-Star',f'{table}[rating]=1'),('1–2 Star',f'{table}[rating] IN {{1,2}}'),('4–5 Star',f'{table}[rating] IN {{4,5}}'),('5-Star',f'{table}[rating]=5')]:
   measures+=f'{prefix} {title} % = DIVIDE(COALESCE(CALCULATE(COUNT({table}[rating]),KEEPFILTERS({predicate})),0),COUNT({table}[rating]))\n'
 (output/'Measures.dax').write_text(measures)
 report={'native_input_manifest_sha256':sha256(native_bundle/'manifest.json'),'network_input_manifest_sha256':sha256(network_bundle/'manifest.json'),'native_catalog_sha256':sha256(catalog_path),'canonical_review_table_rows':len(canonical),'canonical_review_table_scope':'native_source_candidates_not_verified_unique_customer_universe','review_destination_rows':len(destinations),'approved_cross_source_links':0,'unresolved_network_observations':len(destinations),'canonical_customer_review_count':None,'native_rating_sum':sum(int(r['rating']) for r in native),'network_rating_sum':sum(int(r['rating']) for r in network),'native_submission_unknown':len(native),'source_products':len(product_values),'raw_network_bindings_reverified':evidence_count,'audit':audit,'production_write_executed':False,'files_sha256':{p.name:sha256(p) for p in output.iterdir()}}
 (output/'manifest.json').write_text(json.dumps(report,sort_keys=True,indent=2)+'\n');return report
