#!/usr/bin/env python3
"""Seal separately captured native-UI pages; never uses browser or merges CSVs."""
import argparse
import json
import sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from src.processing.bazaarvoice_staging.ui_stage import stage_ui
from src.processing.bazaarvoice_staging.stage import sha256

def safe_summary(value):
    # Exact per-review date exceptions stay only in the sealed local run.
    result=json.loads(json.dumps(value))
    result.get('overlap',{}).pop('date_mismatch_values_without_ids',None)
    return result


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--pages-root',type=Path,required=True)
    p.add_argument('--through-page',type=int)
    p.add_argument('--output-root',type=Path,required=True)
    p.add_argument('--run-id',required=True)
    p.add_argument('--csv-run',type=Path,action='append',default=[])
    p.add_argument('--safe-report',type=Path,required=True)
    p.add_argument('--filter-evidence',type=Path)
    a=p.parse_args()
    paths=sorted(a.pages_root.glob('page-*.json'))
    if a.through_page is not None:
        if a.through_page<1:raise ValueError('through-page must be positive')
        paths=paths[:a.through_page]
    result=stage_ui(paths,output_root=a.output_root,run_id=a.run_id,csv_runs=a.csv_run,filter_evidence=a.filter_evidence)
    result['manifest_sha256']=sha256(a.output_root/a.run_id/'manifest.json')
    result['run_id']=a.run_id
    a.safe_report.write_text(json.dumps(safe_summary(result),sort_keys=True,indent=2)+'\n')
    print(json.dumps({'captured_distinct_ids':result['captured_distinct_ids'],'declared_ui_total':result['declared_ui_total'],'manifest_sha256':result['manifest_sha256']}))
