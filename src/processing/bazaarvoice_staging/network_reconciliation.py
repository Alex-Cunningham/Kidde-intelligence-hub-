"""Reconcile report projections without equating absent optional columns with contradictions."""
from collections import Counter,defaultdict
from itertools import combinations
from pathlib import Path
import json
from src.processing.bazaarvoice_staging.stage import csv_rows,verify,sha256
CORE={'Network Destination (Destination Instance)','Product Name','Review First Moderated Date','Overall Rating','Review Title','Review Text','Product ID','UPC','EAN','Review ID','Review Submission Date'}
def observation_key(row):return (row['Network Destination (Destination Instance)'].strip(),row['Review ID'].strip())
def compare_reports(left,right):
 a={observation_key(r):r for r in left};b={observation_key(r):r for r in right}
 if len(a)!=len(left) or len(b)!=len(right):raise ValueError('duplicate report identity')
 overlap=a.keys()&b.keys();conflicts=Counter();projection=0;exact=0
 for key in overlap:
  x,y=a[key],b[key]
  if not CORE<=x.keys() or not CORE<=y.keys():raise ValueError('required review projection absent')
  differing=[field for field in x.keys()&y.keys() if x[field]!=y[field]]
  conflicts.update(differing)
  if not differing:
   if x==y:exact+=1
   else:projection+=1
 return {'overlap_identities':len(overlap),'identical_full_records':exact,'compatible_different_column_projections':projection,'conflicting_shared_field_counts':dict(conflicts),'all_shared_fields_agree':not conflicts}
def reconcile(runs):
 reports={};metadata=[]
 for run in runs:
  if not verify(run):raise ValueError('unverified stage')
  m=json.loads((run/'manifest.json').read_text());sources=[e for e in m['raw_evidence'] if e['kind']=='network']
  if len(sources)!=1:raise ValueError('expected one source export per run')
  e=sources[0];headers,rows=csv_rows(run/e['stored_path']);reports[run.name]=rows
  metadata.append({'run_id':run.name,'manifest_sha256':sha256(run/'manifest.json'),'source_file_sha256':e['sha256'],'rows':len(rows),'columns':headers,'staged_rows':m['staged_rows'],'quarantined_rows':m['quarantined_rows'],'submission_min':min(r['Review Submission Date'][:10] for r in rows),'submission_max':max(r['Review Submission Date'][:10] for r in rows),'first_moderated_min':min(r['Review First Moderated Date'][:10] for r in rows),'first_moderated_max':max(r['Review First Moderated Date'][:10] for r in rows)})
 pairs=[{'left':a,'right':b,**compare_reports(reports[a],reports[b])} for a,b in combinations(reports,2)]
 if not all(p['all_shared_fields_agree'] for p in pairs):raise ValueError('conflicting shared evidence; no union approved')
 keys=set().union(*(set(observation_key(r) for r in rows) for rows in reports.values()))
 return {'sources':metadata,'pairs':pairs,'raw_observations':sum(len(r) for r in reports.values()),'distinct_source_destination_identities':len(keys),'unique_syndicated_originals_proven':False,'network_product_identity_mapped':False,'date_basis':'CSV Review Submission Date distinct from report Content publish date filter','source_completeness_proven':False,'production_write_executed':False}
