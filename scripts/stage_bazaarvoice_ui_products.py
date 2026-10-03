#!/usr/bin/env python3
"""Seal additive product-dialog evidence and publish aggregate-only local QA."""
import argparse
import csv
from collections import Counter
import json
import sys
from datetime import date
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from src.processing.bazaarvoice_staging.stage import sha256
from src.processing.bazaarvoice_staging.ui_products import stage_products,load_enriched,metrics,select_rows,monthly_products,compare_periods,drillthrough_product,safe_aggregate

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--products-root',type=Path,required=True);p.add_argument('--ui-run',type=Path,required=True)
    p.add_argument('--through-page',type=int);p.add_argument('--catalog',type=Path)
    p.add_argument('--source-kind',choices=['bazaarvoice_native_ui_product_dialogs','bazaarvoice_native_ui_product_dialogs_pre2024_archive'],default='bazaarvoice_native_ui_product_dialogs')
    p.add_argument('--output-root',type=Path,required=True);p.add_argument('--run-id',required=True)
    p.add_argument('--safe-report',type=Path,required=True);p.add_argument('--start',type=date.fromisoformat,required=True)
    p.add_argument('--end-exclusive',type=date.fromisoformat,required=True)
    a=p.parse_args()
    if a.start>=a.end_exclusive:raise ValueError('invalid report period')
    paths=sorted(a.products_root.glob('page-*.json'))
    if a.through_page is not None:
        if a.through_page<1:raise ValueError('through-page must be positive')
        paths=[path for path in paths if int(path.stem.split('-')[-1])<=a.through_page]
    summary=stage_products(paths,ui_run=a.ui_run,output_root=a.output_root,run_id=a.run_id,catalog_path=a.catalog,source_kind=a.source_kind)
    run=a.output_root/a.run_id;rows=load_enriched(run,a.ui_run)
    period=dict(date_basis='ui_displayed_posted_date',start=a.start,end_exclusive=a.end_exclusive)
    overall=metrics(select_rows(rows,**period));groups={}
    for dimension in ('source_moderation_status','source_brand','source_category','source_product_id'):
        values=sorted({r[dimension] for r in rows if r[dimension] is not None})
        groups[dimension]=[{'value':value,**metrics(select_rows(rows,**period,filters={dimension:value}))} for value in values]
    monthly=monthly_products(run,a.ui_run,start=a.start,end_exclusive=a.end_exclusive)
    boundary=date(2024,9,1);periods=[]
    if a.start<min(boundary,a.end_exclusive):periods.append((a.start,min(boundary,a.end_exclusive)))
    if max(a.start,boundary)<a.end_exclusive:periods.append((max(a.start,boundary),a.end_exclusive))
    comparisons=compare_periods(run,a.ui_run,periods=periods)
    checks={'one_row_per_base_review':len(rows)==summary['base_review_count']==len({r['review_id'] for r in rows}),
            'rating_bucket_total':sum(v or 0 for v in overall['star_counts'].values())==(overall['observed_review_volume'] or 0),
            'status_partition_total':sum(v['observed_review_volume'] or 0 for v in groups['source_moderation_status'])==(overall['observed_review_volume'] or 0),
            'monthly_partition_total':sum(v['observed_review_volume'] or 0 for v in monthly)==(overall['observed_review_volume'] or 0),
            'no_approved_model_join':all(r['product_enrichment']['v2_model_id'] is None for r in rows),
            'no_submitted_date_inference':all(r['review_submitted_at'] is None for r in rows)}
    if not all(checks.values()):raise ValueError('enriched aggregate acceptance failed')
    manifest=json.loads((run/'manifest.json').read_text())
    raw_index={}
    for page in manifest['pages']:
        payload=json.loads((run/'raw'/page['filename']).read_text())
        for item in payload['observations']:
            if str(item['review_id']) in raw_index:raise ValueError('duplicate raw product drillthrough identity')
            raw_index[str(item['review_id'])]=(page,item)
    lineage_count=0
    for row in rows:
        extra=row['product_enrichment']
        if extra['product_binding_status']=='MISSING_PRODUCT_CAPTURE':continue
        page,item=raw_index[row['review_id']]
        if page['sha256']!=extra['product_evidence_sha256'] or item['card_ordinal']!=extra['source_card_ordinal'] or page['source_ui_page_sha256']!=extra['source_ui_page_sha256']:raise ValueError('raw product drillthrough binding mismatch')
        lineage_count+=1
    checks['all_captured_raw_product_drillthroughs_verified']=lineage_count==summary['product_capture_observations']
    if not checks['all_captured_raw_product_drillthroughs_verified']:raise ValueError('incomplete raw product drillthrough validation')
    bound=[r for r in rows if r['product_enrichment']['product_binding_status']=='VISIBLE_SOURCE_PRODUCT_ID']
    for row in bound[:1]+bound[-1:]:drillthrough_product(run,a.ui_run,row['review_id'])
    catalog_activity={}
    if manifest['catalog']:
        with (run/manifest['catalog']['stored_path']).open(newline='',encoding='utf-8-sig') as handle:
            catalog_rows=list(csv.DictReader(handle))
        catalog_by_id={}
        for item in catalog_rows:catalog_by_id.setdefault(item['Product ID'].strip(),[]).append(item)
        catalog_activity=dict(Counter((catalog_by_id[r['source_product_id']][0].get('Product Status') or 'Unknown') for r in rows if r['product_enrichment']['catalog_binding_status']=='EXACT_SOURCE_CATALOG_ID'))
    report={'catalog_activity_review_counts':catalog_activity,'build':summary,'run_id':a.run_id,'manifest_sha256':sha256(run/'manifest.json'),
            'period':{'start':a.start.isoformat(),'end_exclusive':a.end_exclusive.isoformat(),'date_basis':'ui_displayed_posted_date'},
            'overall_all_recorded_statuses':overall,'source_groups':groups,'monthly_displayed_posted_date':monthly,
            'september_2024_boundary':comparisons,'aggregate_checks':checks,'raw_product_drillthrough_verified_count':lineage_count,
            'limits':['All recorded moderation statuses by default; not a published review population','UI Posted date is not proven equivalent to submitted or published date','Source product/brand/category labels are not approved V2 taxonomy','Product dimension summaries cover captured eligible dialogs only','No CSV corpus merge; no client completeness claim']}
    a.safe_report.write_text(json.dumps(safe_aggregate(report),sort_keys=True,indent=2)+'\n')
    print(json.dumps({'base_reviews':len(rows),'product_capture_observations':summary['product_capture_observations'],'statuses':summary['source_moderation_counts'],'binding_statuses':summary['binding_status_counts'],'manifest_sha256':report['manifest_sha256']}))
