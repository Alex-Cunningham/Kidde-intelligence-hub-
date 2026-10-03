#!/usr/bin/env python3
"""Inspect resumable archive capture or explicitly seal a complete source population locally."""
import argparse,json,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from src.processing.bazaarvoice_staging.ui_archive import inspect_archive,seal_archive
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--history-root',type=Path,required=True);p.add_argument('--primary-run',type=Path,required=True);p.add_argument('--safe-report',type=Path,required=True);p.add_argument('--seal',action='store_true');p.add_argument('--output-root',type=Path);p.add_argument('--run-id');p.add_argument('--filter-evidence',type=Path);a=p.parse_args();paths=sorted(a.history_root.glob('page-*.json'))
 if a.seal:
  if not a.output_root or not a.run_id:raise ValueError('new output root/run ID required to seal')
  result=seal_archive(paths,a.primary_run,output_root=a.output_root,run_id=a.run_id,filter_evidence=a.filter_evidence)
 else:result=inspect_archive(paths,a.primary_run)
 a.safe_report.write_text(json.dumps(result,sort_keys=True,indent=2)+'\n');print(json.dumps({k:v for k,v in result.items() if k not in ('pages','summary','missing_pages')}))
