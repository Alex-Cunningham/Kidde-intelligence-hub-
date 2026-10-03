#!/usr/bin/env python3
"""Create immutable local SQLite evidence serving and metadata-only aggregate QA."""
import argparse
import json
import sys
from datetime import date
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.intelligence.bazaarvoice_local_serving import build_database, summarize, monthly_trends, engagement_boundary, drillthrough, source_destination_summaries, validate_aggregates


def safe(value):
    if isinstance(value, dict):
        return {k: safe(v) for k,v in value.items() if k != 'review_keys'}
    if isinstance(value, list):
        return [safe(v) for v in value]
    return value


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--run', type=Path, action='append', required=True)
    p.add_argument('--acquisition-sidecar', type=Path, action='append', default=[])
    p.add_argument('--database', type=Path, required=True)
    p.add_argument('--report', type=Path, required=True)
    p.add_argument('--start', type=date.fromisoformat, required=True)
    p.add_argument('--end-exclusive', type=date.fromisoformat, required=True)
    args = p.parse_args()
    metadata = build_database(args.run, args.database, acquisition_sidecars=args.acquisition_sidecar)
    totals = summarize(args.database, start=args.start, end_exclusive=args.end_exclusive)
    verified = 0
    for key in totals['review_keys']:
        drillthrough(args.database, key)
        verified += 1
    report = {'build': metadata, 'overall': totals,
              'by_source': {kind: summarize(args.database,start=args.start,end_exclusive=args.end_exclusive,filters={'source_kind':kind}) for kind in ('native','network')},
              'by_source_destination': source_destination_summaries(args.database,start=args.start,end_exclusive=args.end_exclusive),
              'monthly': monthly_trends(args.database,start=args.start,end_exclusive=args.end_exclusive),
              'engagement_boundary': engagement_boundary(args.database,start=args.start,end_exclusive=args.end_exclusive),
              'drillthrough_identities_verified': verified,
              'limitations': ['Source observations are not unique syndicated originals', 'No client retailer crosswalk or V2 model mapping', 'Missing months remain null', 'Unknown publication/report/collection dates remain null']}
    report['aggregate_acceptance'] = validate_aggregates(totals, report['monthly'], report['by_source'], report['by_source_destination'])
    args.report.write_text(json.dumps(safe(report), indent=2, sort_keys=True) + '\n')
    print(json.dumps({'served_identities':metadata['served_identities'], 'verified_drillthrough':verified, 'database_sha256':metadata['database_sha256']}))
