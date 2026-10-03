#!/usr/bin/env python3
"""Export separate network evidence from a verified local serving database, never merge native facts."""
import argparse,csv,hashlib,json,sqlite3,sys
from datetime import date,timedelta
from decimal import Decimal
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from src.processing.bazaarvoice_staging.stage import csv_rows,sha256,_row_hash,verify,observed_date
from src.processing.bazaarvoice_staging.v2_integration import write_csv
from src.intelligence.bazaarvoice_local_serving import monthly_trends

def build(database,serving_report,output,ui_receipt=None):
 if ui_receipt:
  evidence=json.loads(ui_receipt.read_text())
  if not evidence.get('reports') or any(r.get('dateFilterLabel')!='Content publish date' for r in evidence['reports']):raise ValueError('unverified publication-filter receipt')
 receipt=json.loads(serving_report.read_text())
 if sha256(database)!=receipt['build']['database_sha256']:raise ValueError('serving database hash mismatch')
 if output.exists():raise FileExistsError('immutable network export exists')
 con=sqlite3.connect(f'file:{database.resolve()}?mode=ro',uri=True);con.row_factory=sqlite3.Row
 records=[dict(r) for r in con.execute('SELECT * FROM reviews ORDER BY identity_key')];links=[dict(r) for r in con.execute('SELECT * FROM lineage ORDER BY identity_key')];lineage={};cache={};runs=set()
 for link in links:
  run=Path(link['run_dir']);runs.add(run)
  if sha256(run/'manifest.json')!=link['manifest_sha256']:raise ValueError('manifest binding changed')
  path=run/link['raw_relative_path']
  if path not in cache:
   if sha256(path)!=link['raw_file_sha256']:raise ValueError('raw source changed')
   cache[path]=csv_rows(path)[1]
  raw=cache[path][link['csv_record_number']-2]
  if _row_hash(raw)!=link['record_sha256']:raise ValueError('raw record binding changed')
  lineage.setdefault(link['identity_key'],[]).append((link,raw))
 if not all(verify(run) for run in runs):raise ValueError('stage seal changed')
 rows=[]
 for r in records:
  if r['source_kind']!='network':raise ValueError('network-only serving required')
  observations=lineage[r['identity_key']];raw=observations[0][1]
  if any(other!=raw for _,other in observations):raise ValueError('conflicting raw identity')
  if raw['Review ID']!=r['source_review_id'] or raw['Network Destination (Destination Instance)']!=r['destination_instance']:raise ValueError('raw identity mismatch')
  rating=Decimal(r['rating'])
  if not rating.is_finite() or rating not in (1,2,3,4,5):raise ValueError('invalid discrete served rating')
  if Decimal(raw['Overall Rating'])!=rating:raise ValueError('served rating differs from raw evidence')
  if raw['Product ID'].strip()!=r['source_product_id']:raise ValueError('served product differs from raw evidence')
  for raw_field,date_field,text_field in [('Review Submission Date','submitted_date','submitted_raw'),('Review First Moderated Date','first_moderated_date','first_moderated_raw')]:
   if raw[raw_field]!=r[text_field] or observed_date(raw[raw_field])!=r[date_field]:raise ValueError('served date differs from raw evidence')
  product_key=hashlib.sha256(json.dumps(['network',r['destination_instance'],r['source_product_id']],separators=(',',':')).encode()).hexdigest()
  rows.append({'review_key':r['identity_key'],'external_review_id':r['source_review_id'],'source_kind':'network','destination_instance':r['destination_instance'],'source_product_key':product_key,'source_product_id':r['source_product_id'],'source_product_name':raw.get('Product Name'),'review_submission_date':r['submitted_date'],'review_submission_raw':r['submitted_raw'],'review_first_moderated_date':r['first_moderated_date'],'review_first_moderated_raw':r['first_moderated_raw'],'review_published_at':None,'collected_at':None,'rating':int(rating),'review_title':raw.get('Review Title'),'review_text':raw.get('Review Text'),'source_brand':None,'model_id':None,'generation':None,'mapping_status':'network_product_id_unmapped','date_basis':'CSV Review Submission Date; source timezone unknown','unique_syndicated_original_proven':False,'evidence_lineage_json':json.dumps([dict(link) for link,_ in observations],sort_keys=True)})
 if len(rows)!=len({r['review_key'] for r in rows}) or len(rows)!=receipt['build']['served_identities']:raise ValueError('fact grain mismatch')
 output.mkdir(parents=True);write_csv(output/'NetworkReviewExplorer.csv',rows)
 dates=[];day=date(2024,1,1)
 while day<date(2026,10,4):dates.append({'date':day.isoformat(),'month_start':day.replace(day=1).isoformat()});day+=timedelta(days=1)
 write_csv(output/'NetworkDate.csv',dates)
 monthly=monthly_trends(database,start=date(2024,1,1),end_exclusive=date(2026,10,4))
 fields=('observed_review_volume','average_rating','one_star_percentage','one_two_star_percentage','four_five_star_percentage','five_star_percentage')
 write_csv(output/'NetworkMonthlyTrend.csv',[{'month':m['start'],'observed_review_volume':m['observed_review_volume'],'average_rating':m['average_rating'],'one_star_percentage':m['star_percentages']['1'],'one_two_star_percentage':m['one_two_star_percentage'],'four_five_star_percentage':m['four_five_star_percentage'],'five_star_percentage':m['star_percentages']['5'],'coverage':m['coverage']} for m in monthly])
 write_csv(output/'NetworkCoverage.csv',[{'source':'Bazaarvoice network','observed_source_destination_identities':len(rows),'complete':False,'date_basis':'CSV Review Submission Date','native_fact_combined':False,'syndicated_originals_deduplicated':False}])
 (output/'NetworkMeasures.dax').write_text('''Network Review Volume = IF(COUNTROWS(NetworkReviewExplorer)=0,BLANK(),DISTINCTCOUNT(NetworkReviewExplorer[review_key]))
Network Average Rating = AVERAGE(NetworkReviewExplorer[rating])
Network Rated Review Volume = COUNT(NetworkReviewExplorer[rating])
Network 1-Star % = DIVIDE(COALESCE(CALCULATE([Network Rated Review Volume],KEEPFILTERS(NetworkReviewExplorer[rating]=1)),0),[Network Rated Review Volume])
Network 1–2 Star % = DIVIDE(COALESCE(CALCULATE([Network Rated Review Volume],KEEPFILTERS(NetworkReviewExplorer[rating] IN {1,2})),0),[Network Rated Review Volume])
Network 4–5 Star % = DIVIDE(COALESCE(CALCULATE([Network Rated Review Volume],KEEPFILTERS(NetworkReviewExplorer[rating] IN {4,5})),0),[Network Rated Review Volume])
Network 5-Star % = DIVIDE(COALESCE(CALCULATE([Network Rated Review Volume],KEEPFILTERS(NetworkReviewExplorer[rating]=5)),0),[Network Rated Review Volume])
''')
 result={'fact_rows':len(rows),'distinct_review_keys':len(rows),'rating_sum':sum(r['rating'] for r in rows),'distinct_source_product_keys':len({r['source_product_key'] for r in rows}),'raw_drillthrough_bindings_verified':len(rows),'input_database_sha256':sha256(database),'report_ui_filter_receipt_sha256':sha256(ui_receipt) if ui_receipt else None,'report_filter_date_basis':'Content publish date' if ui_receipt else 'unverified','report_filter_receipt_scope':'New seven exports only; prior September export filter not covered by this receipt','source_submission_date_verified_as_csv_field':True,'source_timezone_verified':False,'published_date_equivalence_proven':False,'native_union':False,'approved_v2_model_mappings':0,'production_write_executed':False,'files_sha256':{p.name:sha256(p) for p in output.iterdir()}}
 (output/'manifest.json').write_text(json.dumps(result,sort_keys=True,indent=2)+'\n');con.close();return result
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--database',type=Path,required=True);p.add_argument('--serving-report',type=Path,required=True);p.add_argument('--output',type=Path,required=True);p.add_argument('--safe-report',type=Path,required=True);p.add_argument('--ui-receipt',type=Path);a=p.parse_args();r=build(a.database,a.serving_report,a.output,a.ui_receipt);a.safe_report.write_text(json.dumps(r,sort_keys=True,indent=2)+'\n');print(json.dumps({k:v for k,v in r.items() if k!='files_sha256'}))
