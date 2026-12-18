"""Compare sealed read-only inventories. Exits nonzero on any unapproved difference."""
import argparse,hashlib,json
from pathlib import Path

SCHEMA_KEYS=('tables','columns','indexes','foreign_keys','checks','modules','synonyms','principals','role_members','permissions','credentials_metadata','external_data_sources','identity_columns','database_settings')
def canonical(records, section, restore=False):
 rows=[]
 for row in records:
  row=dict(row)
  if restore and section=='tables':row.pop('object_id',None)
  if restore and section=='database_settings':row.pop('name',None)
  if restore and section=='indexes' and row.get('constraint_is_system_named'):row['index_name']='<engine-assigned constraint name>'
  if restore and section=='foreign_keys' and row.get('is_system_named'):row['constraint_name']='<engine-assigned constraint name>'
  if restore and section=='checks' and row.get('is_system_named'):row['name']='<engine-assigned constraint name>'
  rows.append(row)
 return sorted((json.dumps(r,sort_keys=True,ensure_ascii=False,separators=(',',':')) for r in rows))

def compare(source,target,restore=False,principal_exceptions=()):
 if not source.get('data_fingerprints_requested') or not target.get('data_fingerprints_requested'):raise ValueError('Complete table fingerprints are required')
 if source.get('identity',{}).get('snapshot_isolation')!='ON' or target.get('identity',{}).get('snapshot_isolation')!='ON':raise ValueError('SNAPSHOT isolation is required')
 sections={k:canonical(source[k],k,restore)==canonical(target[k],k,restore) for k in SCHEMA_KEYS}
 applied=[]
 if principal_exceptions:
  if not restore:raise ValueError('Principal exceptions only apply to a separate restore')
  before=canonical(source['principals'],'principals');after=canonical(target['principals'],'principals')
  for exception in principal_exceptions:
   if not exception.get('reason') or exception.get('login_ready') is not False:raise ValueError('Unqualified principal exception')
   old=json.dumps(exception['source'],sort_keys=True,ensure_ascii=False,separators=(',',':'));new=json.dumps(exception['target'],sort_keys=True,ensure_ascii=False,separators=(',',':'))
   if old not in before or new not in after:raise ValueError('Principal exception does not exactly match observed inventories')
   before.remove(old);after.remove(new);applied.append(exception)
  sections['principals']=before==after
 a={(r['schema'],r['table']):r for r in source['fingerprints']};b={(r['schema'],r['table']):r for r in target['fingerprints']}
 if len(a)!=len(source['fingerprints']) or len(b)!=len(target['fingerprints']):raise ValueError('Duplicate table fingerprint')
 expected={(r['schema_name'],r['table_name']) for r in source['tables']}
 if set(a)!=expected or set(b)!={(r['schema_name'],r['table_name']) for r in target['tables']}:raise ValueError('Missing table fingerprint')
 table_checks=[{'table':'.'.join(k),'match':a.get(k)==b.get(k),'source_rows':a.get(k,{}).get('rows'),'target_rows':b.get(k,{}).get('rows')} for k in sorted(set(a)|set(b))]
 return {'schema_version':1,'verified':all(sections.values()) and all(t['match'] for t in table_checks),'mode':'restore' if restore else 'production_unchanged','schema_sections':sections,'table_checks':table_checks,'table_count':len(a),'total_base_table_rows':sum(t['rows'] for t in a.values()),'excluded_data_columns':[{'table':'.'.join(k),**e} for k,v in sorted(a.items()) for e in v['excluded_columns']],'normalizations':['database name and engine-assigned table object_id','only constraint names explicitly marked is_system_named by SQL catalog'] if restore else [],'principal_exceptions':applied,'external_identity_binding_verified':False if applied else None,'source_mutation_commands':0}

def main():
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('--source',type=Path,required=True);p.add_argument('--target',type=Path,required=True);p.add_argument('--output',type=Path,required=True);p.add_argument('--restore',action='store_true');p.add_argument('--principal-exceptions',type=Path);a=p.parse_args()
 if a.output.exists():raise FileExistsError(a.output)
 result=compare(json.loads(a.source.read_text()),json.loads(a.target.read_text()),a.restore,json.loads(a.principal_exceptions.read_text()) if a.principal_exceptions else ())
 result['input_sha256']={label:hashlib.sha256(path.read_bytes()).hexdigest() for label,path in [('source',a.source),('target',a.target)]};a.output.write_text(json.dumps(result,indent=2)+'\n');print(json.dumps({'verified':result['verified'],'output':str(a.output),'schema_sections':result['schema_sections']}));raise SystemExit(0 if result['verified'] else 1)
if __name__=='__main__':main()
