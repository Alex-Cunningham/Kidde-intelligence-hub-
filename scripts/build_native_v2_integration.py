#!/usr/bin/env python3
"""Build local native canonical candidates and Power BI import tables; no network writes."""
import argparse,json,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from src.processing.bazaarvoice_staging.v2_integration import build
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--ui-run',type=Path,required=True);p.add_argument('--products-run',type=Path,required=True);p.add_argument('--output',type=Path,required=True);p.add_argument('--safe-report',type=Path,required=True);a=p.parse_args()
 report=build(a.ui_run,a.products_run,a.output);a.safe_report.write_text(json.dumps(report,sort_keys=True,indent=2)+'\n');print(json.dumps(report['layer_counts']))
