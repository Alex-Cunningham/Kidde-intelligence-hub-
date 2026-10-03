"""Separate pre-2024 archive inspection and immutable sealing; never enters primary facts."""
from pathlib import Path
import json
from .ui_stage import parse_page,stage_ui,verify_ui
from .stage import sha256
ARCHIVE_KIND='bazaarvoice_native_ui_pre2024_archive'
PRODUCT_KIND='bazaarvoice_native_ui_product_dialogs_pre2024_archive'

def inspect_archive(paths,primary_run,*,expected_total=4470,requested_start='2000-01-01',requested_end='2023-12-31'):
 if not verify_ui(primary_run):raise ValueError('primary source seal changed')
 primary_manifest=json.loads((primary_run/'manifest.json').read_text())
 if any(p['requested_start']<=requested_end for p in primary_manifest['pages']):raise ValueError('requested source ranges overlap')
 primary_ids={json.loads(line)['review_id'] for line in (primary_run/'staged_ui.jsonl').read_text().splitlines()}
 if not paths or len({p.resolve() for p in paths})!=len(paths):raise ValueError('missing or repeated archive inputs')
 parsed=sorted([parse_page(p,source_kind=ARCHIVE_KIND) for p in paths],key=lambda x:x[0]['page_number']);pages=[m for m,_ in parsed];rows=[r for _,records in parsed for r in records]
 if any((p['requested_start'],p['requested_end'],p['declared_ui_total'])!=(requested_start,requested_end,expected_total) for p in pages):raise ValueError('archive scope or declared total changed')
 if len({p['page_number'] for p in pages})!=len(pages):raise ValueError('repeated archive page number')
 ids={r['review_id'] for r in rows}
 if len(ids)!=len(rows):raise ValueError('duplicate archive Review ID across pages')
 if ids&primary_ids:raise ValueError('archive and primary source identities overlap; quarantine before merging')
 expected_pages=(expected_total+24)//25;missing=sorted(set(range(1,expected_pages+1))-{p['page_number'] for p in pages})
 complete=not missing and len(rows)==expected_total
 return {'source_kind':ARCHIVE_KIND,'requested_start':requested_start,'requested_end':requested_end,'declared_ui_total':expected_total,'captured_pages':len(pages),'expected_pages':expected_pages,'captured_distinct_source_ids':len(rows),'missing_pages':missing,'declared_ui_population_fully_captured':complete,'primary_source_distinct_ids':len(primary_ids),'primary_archive_source_id_overlap':0,'primary_manifest_sha256':sha256(primary_run/'manifest.json'),'source_range_partition_disjoint':True,'submission_date_equivalence_proven':False,'canonical_customer_universe_proven':False,'included_in_primary_model':False,'pages':pages,'production_write_executed':False}

def seal_archive(paths,primary_run,*,output_root,run_id,filter_evidence=None,expected_total=4470):
 report=inspect_archive(paths,primary_run,expected_total=expected_total)
 if not report['declared_ui_population_fully_captured']:raise ValueError('archive incomplete; inspect missing pages and resume without overwrites')
 summary=stage_ui(paths,output_root=output_root,run_id=run_id,filter_evidence=filter_evidence,source_kind=ARCHIVE_KIND)
 report.update(archive_manifest_sha256=sha256(output_root/run_id/'manifest.json'),archive_run_id=run_id,summary=summary)
 # All values are aggregate metadata except summary exception tuples; no CSV references are used here.
 return report
