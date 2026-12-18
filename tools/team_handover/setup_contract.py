"""Verify exact setup assets and the separately sealed SQL restore evidence offline."""
import hashlib,importlib.util,json,xml.etree.ElementTree as ET,zipfile
from pathlib import Path
W='{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'

def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()
def word_prompt(path,bookmark="exact_codex_setup_prompt_text"):
 with zipfile.ZipFile(path) as z:root=ET.fromstring(z.read('word/document.xml'))
 ps=[p for p in root.iter(W+'p') if any(b.get(W+'name')==bookmark for b in p.iter(W+'bookmarkStart'))]
 if len(ps)!=1:raise ValueError('Exact prompt bookmark missing or duplicated')
 return ''.join(e.text or '' if e.tag==W+'t' else '\n' if e.tag==W+'br' else '\t' if e.tag==W+'tab' else '' for e in ps[0].iter())+'\n'

def verify_prompt(root,downloads,index):
 root=Path(root);downloads=Path(downloads)
 files=index['files'];names=[x['file'] for x in files]
 expected={index['prompt_file'],index['sop_file']}
 if index.get('handoff_file'):expected.add(index['handoff_file'])
 if len(names)!=len(set(names)) or set(names)!=expected:raise ValueError('Setup file list mismatch')
 for item in files:
  if Path(item['file']).name!=item['file'] or item['file'] in ('','..','.'):raise ValueError('Unsafe setup filename')
  p=downloads/item['file']
  if p.stat().st_size!=item['bytes'] or sha(p)!=item['sha256']:raise ValueError('Setup asset seal mismatch: '+item['file'])
 body=(root/'docs/handover/CODEX_SETUP_PROMPT.txt').read_bytes();md=(root/'CODEX_SETUP_PROMPT.md').read_text().split('```text\n',1)[1].split('```',1)[0].encode()
 sop=root/'docs/operating_manual/Kidde_Intelligence_Hub_Operating_Manual.docx'
 if body!=md or body!=(downloads/index['prompt_file']).read_bytes():raise ValueError('GitHub prompt copies differ')
 if word_prompt(sop).encode()!=body or word_prompt(downloads/index['sop_file']).encode()!=body:raise ValueError('SOP exact prompt differs')
 if sop.read_bytes()!=(downloads/index['sop_file']).read_bytes():raise ValueError('Published SOP differs from checkout')
 text=body.decode()
 for required in ('azure-sql-handoff.zip','production-inventory-final.json','new empty destination','paid_collection_paused and amazon_paused true'):
  if required not in text:raise ValueError('Required setup instruction missing: '+required)
 handoff_verified=False
 if index.get('handoff_file'):
  plain=(root/'docs/handover/HANDOFF_MESSAGE.txt').read_bytes();formatted=(root/'HANDOFF.md').read_text().replace('**','').replace('`','');normalized='\n'.join(line.rstrip() for line in formatted.splitlines())+'\n'
  if normalized.encode()!=plain or (downloads/index['handoff_file']).read_bytes()!=plain or word_prompt(sop,'exact_handoff_message_text').encode()!=plain:raise ValueError('Exact handoff message differs')
  handoff_verified=True
 return {'handoff_message_word_markdown_and_download_identical':handoff_verified,'prompt_sha256':hashlib.sha256(body).hexdigest(),'github_plain_text_markdown_and_word_identical':True,'published_sop_matches_checkout':True}

def verify_sql(root,payload):
 root=Path(root);payload=Path(payload);receipt=json.loads((payload/'verification.json').read_text());bacpac=payload/receipt['bacpac']['file']
 if sha(bacpac)!=receipt['bacpac']['sha256'] or bacpac.stat().st_size!=receipt['bacpac']['bytes']:raise ValueError('BACPAC seal mismatch')
 with zipfile.ZipFile(bacpac) as z:
  if z.testzip() is not None:raise ValueError('BACPAC internal CRC failed')
  model=ET.fromstring(z.read('model.xml'));counts={t:sum(e.get('Type')==t for e in model.iter() if e.tag.endswith('}Element')) for t in ['SqlTable','SqlView']}
 if counts!={'SqlTable':59,'SqlView':24}:raise ValueError('BACPAC model object counts differ')
 spec=importlib.util.spec_from_file_location('sql_inventory_compare',root/'tools/team_handover/sql/compare_inventory.py');m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
 source=json.loads((payload/'production-inventory-final.json').read_text());target=json.loads((payload/'restored-inventory-final.json').read_text());exceptions=json.loads((payload/'principal-exceptions.json').read_text());comparison=m.compare(source,target,True,exceptions)
 if not comparison['verified'] or comparison['table_count']!=59 or comparison['total_base_table_rows']!=62208:raise ValueError('Sealed SQL restore evidence failed replay')
 if next(t['exact_rows'] for t in source['tables'] if t['schema_name']=='dbo' and t['table_name']=='reviews')!=15003:raise ValueError('Review count mismatch')
 a=json.loads((payload/'production-extra.json').read_text());b=json.loads((payload/'restored-extra.json').read_text())
 if len(a['view_fingerprints'])!=24 or len(a['computed_column_fingerprints'])!=1:raise ValueError('Missing derived-value proof')
 for key in ['view_fingerprints','computed_column_fingerprints']:
  if a[key]!=b[key]:raise ValueError('Derived values differ')
 if not json.loads((payload/'restore-integrity.json').read_text())['verified']:raise ValueError('Constraint/index verification failed')
 for flag in ['paid_collection_paused','amazon_paused','all_59_table_counts_and_data_hashes_match','source_data_schema_permissions_and_recorded_config_unchanged']:
  if receipt.get(flag) is not True:raise ValueError('Expected SQL backup control missing: '+flag)
 return {'bacpac_sha256':sha(bacpac),'bacpac_crc_and_model_verified':True,'tables':59,'views':24,'reviews_rows':15003,'sealed_native_restore_evidence_replayed':True,'derived_value_fingerprints_match':True,'fresh_native_sql_import_performed':False,'new_microsoft_account_restore_verified':False,'external_identity_rebinding_required':True}
