#!/usr/bin/env python3
"""Build unified source review/destination evidence locally; never infer cross-source merges."""
import argparse,json,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from src.processing.bazaarvoice_staging.unified_review_evidence import build
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--native-bundle',type=Path,required=True);p.add_argument('--network-bundle',type=Path,required=True);p.add_argument('--catalog',type=Path,required=True);p.add_argument('--output',type=Path,required=True);p.add_argument('--safe-report',type=Path,required=True);a=p.parse_args();report=build(a.native_bundle,a.network_bundle,a.catalog,a.output);a.safe_report.write_text(json.dumps(report,sort_keys=True,indent=2)+'\n');print(json.dumps({k:v for k,v in report.items() if k!='files_sha256'}))
