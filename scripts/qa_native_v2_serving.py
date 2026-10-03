#!/usr/bin/env python3
"""Read-only source-to-local-serving scenario QA; does not execute DAX or Power BI."""
import argparse, hashlib, json, sqlite3, sys
from collections import Counter
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from src.processing.bazaarvoice_staging.ui_products import load_enriched

def run(bundle, ui_run, product_run):
    source=load_enriched(product_run,ui_run)
    cases=[('full_history','2024-01-01','2026-10-04',{}),('2024_only','2024-01-01','2025-01-01',{}),('before_engagement','2024-01-01','2024-09-01',{}),('engagement_onward','2024-09-01','2026-10-04',{}),('august_2026','2026-08-01','2026-09-01',{}),('empty_observed_october','2026-10-01','2026-10-04',{}),('single_review',None,None,{'external_review_id':source[0]['review_id']})]
    cases += [('rating_'+str(i),None,None,{'rating':i}) for i in range(1,6)]
    cases += [('status_'+s,None,None,{'source_moderation_status':s}) for s in ('Approved','Rejected','Pending')]
    cases += [('source_product_'+p,None,None,{'source_product_id':p}) for p in sorted({r['source_product_id'] for r in source})]
    mapping={'external_review_id':'review_id','rating':'rating','source_product_id':'source_product_id','source_moderation_status':'source_moderation_status'}
    results=[]
    with sqlite3.connect('file:'+str((bundle/'v2_native.sqlite').resolve())+'?mode=ro',uri=True) as db:
        for name,start,end,filters in cases:
            expected=[r for r in source if (not start or r['ui_displayed_posted_date']>=start) and (not end or r['ui_displayed_posted_date']<end) and all(r[mapping[k]]==v for k,v in filters.items())]
            where=[];params=[]
            if start:where.append('ui_displayed_posted_date>=?');params.append(start)
            if end:where.append('ui_displayed_posted_date<?');params.append(end)
            for key,value in filters.items():where.append(key+'=?');params.append(value)
            clause=' WHERE '+' AND '.join(where) if where else ''
            rows=db.execute('SELECT external_review_id,rating,review_key FROM vw_v2_review_performance'+clause,params).fetchall()
            if Counter((r[0],r[1]) for r in rows)!=Counter((r['review_id'],r['rating']) for r in expected):raise ValueError('Source/serving mismatch: '+name)
            if len(rows)!=len({r[2] for r in rows}):raise ValueError('Join multiplication: '+name)
            n=len(rows);stars=Counter(r[1] for r in rows);mean=sum(r[1] for r in rows)/n if n else None
            numeric=db.execute('SELECT COUNT(DISTINCT review_key),AVG(rating),SUM(rating) FROM vw_v2_review_performance'+clause,params).fetchone()
            if numeric!=(n,mean,sum(r[1] for r in rows) if n else None):raise ValueError('Aggregate mismatch: '+name)
            percentages={label:100*sum(stars[i] for i in bins)/n if n else None for label,bins in [('one_star',[1]),('one_two_star',[1,2]),('four_five_star',[4,5]),('five_star',[5])]}
            if any(v is not None and not 0<=v<=100 for v in percentages.values()):raise ValueError('Percentage bounds: '+name)
            results.append({'case':name,'observed_volume':n if n else None,'average_rating':mean,'star_counts':{str(i):stars[i] if n else None for i in range(1,6)},'shares_percent':percentages,'raw_identity_reconciled':True,'join_multiplication':False})
    dax=(bundle/'Measures.dax').read_text()
    if dax.count('KEEPFILTERS(')<4:raise ValueError('Rating-share measures must preserve slicer context')
    if dax.count('COALESCE(CALCULATE(')<4:raise ValueError('Absent star must be zero within a nonempty population')
    return {'bundle_manifest_sha256':hashlib.sha256((bundle/'manifest.json').read_bytes()).hexdigest(),'source_manifest_sha256':hashlib.sha256((ui_run/'manifest.json').read_bytes()).hexdigest(),'cases_passed':len(results),'cases':results,'date_basis':'ui_displayed_posted_date','model_generation_filter_status':'unavailable_unapproved','submitted_date_filter_status':'unavailable_unverified','dax_rating_context_static_guard':True,'power_bi_runtime_executed':False,'production_write_executed':False}

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    for name in ('bundle','ui-run','product-run','output'):p.add_argument('--'+name,type=Path,required=True)
    a=p.parse_args();result=run(a.bundle,a.ui_run,a.product_run);a.output.write_text(json.dumps(result,indent=2)+'\n');print(json.dumps({'cases_passed':result['cases_passed'],'power_bi_runtime_executed':False}))
