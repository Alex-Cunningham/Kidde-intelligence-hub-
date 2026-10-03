"""Additive visible product-dialog enrichment over a sealed native UI corpus."""
from __future__ import annotations
import json
import re
import shutil
from collections import Counter, defaultdict
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path
from urllib.parse import urlsplit
from .stage import sha256, csv_rows, write_json, write_jsonl
from .ui_stage import verify_ui

PRODUCT_DIMENSIONS={'source_product_id','source_brand','source_category','source_category_id'}
DIMENSIONS=PRODUCT_DIMENSIONS|{'source_moderation_status'}
MISSING={'','not provided'}


def _normal(value):return ' '.join(value.split())


def moderation_from_card(card):
    lines=card['visible_text'].splitlines()
    tail=lines[-7:]
    if len(tail)!=7 or tail[1]!='Last moderated' or tail[5:]!=['Moderation details','Review details'] or tail[2]!='' or tail[4]!='' or tail[0] not in {'Approved','Rejected','Pending'}:
        raise ValueError('unrecognized moderation footer; no body-word inference')
    raw=tail[3]
    parsed=datetime.strptime(raw,'%B %d, %Y').date().isoformat() if raw else None
    return {'source_moderation_status':tail[0],'ui_last_moderated_date_raw':raw,'ui_last_moderated_date':parsed}


def _base(ui_run):
    if not verify_ui(ui_run):raise ValueError('base UI seal failed')
    manifest=json.loads((ui_run/'manifest.json').read_text())
    rows=[json.loads(line) for line in (ui_run/'staged_ui.jsonl').read_text().splitlines()]
    if len({r['review_id'] for r in rows})!=len(rows):raise ValueError('base UI duplicate identity')
    if any(type(r['rating']) is not int or r['rating'] not in range(1,6) for r in rows):raise ValueError('invalid base discrete rating')
    source_moderation={}
    for page in manifest['pages']:
        raw=json.loads((ui_run/'raw'/page['filename']).read_text())
        expected=[r for r in rows if r['page_number']==page['page_number']]
        if len(raw['cards'])!=len(expected):raise ValueError('base raw card count mismatch')
        for card,row in zip(raw['cards'],expected):
            ids=re.findall(r'^Review ID:\s*(\d+)\s*$',card['visible_text'],re.M)
            if ids!=[row['review_id']]:raise ValueError('base raw identity order mismatch')
            source_moderation[row['review_id']]=moderation_from_card(card)
    for row in rows:row.update(source_moderation[row['review_id']])
    return manifest,rows


def parse_products(path, base_pages, base_rows, *, source_kind='bazaarvoice_native_ui_product_dialogs'):
    if source_kind not in ('bazaarvoice_native_ui_product_dialogs','bazaarvoice_native_ui_product_dialogs_pre2024_archive'):raise ValueError('unsupported product source kind')
    value=json.loads(path.read_text())
    if value.get('schema_version')!=1 or value.get('source_kind')!=source_kind:raise ValueError('unsupported product evidence')
    number=value.get('page_number',value.get('page'))
    if type(number) is not int or number not in base_pages:raise ValueError('unknown source page')
    page=base_pages[number]
    pagination=re.fullmatch(r'([\d,]+) - ([\d,]+) of ([\d,]+) Reviews',value.get('pagination',''))
    if 'pagination' in value and (not pagination or tuple(int(v.replace(',','')) for v in pagination.groups())!=(page['first'],page['last'],page['declared_ui_total'])):raise ValueError('product pagination differs from sealed UI page')
    if value['source_page_sha256']!=page['sha256']:raise ValueError('product source-page hash mismatch')
    if (value['requested_start'],value['requested_end'])!=(page['requested_start'],page['requested_end']):raise ValueError('product requested scope mismatch')
    url=urlsplit(value['source_url']);route=re.fullmatch(r'/ratingsandreviews/reviews(?:/([1-9]\d*))?',url.path)
    if url.scheme!='https' or url.netloc!='portal.bazaarvoice.com' or not route or int(route.group(1) or 1)!=number:raise ValueError('product source route/page mismatch')
    observed=datetime.fromisoformat(value['observed_at_utc'].replace('Z','+00:00'))
    if observed.tzinfo is None or observed.utcoffset()!=timezone.utc.utcoffset(observed):raise ValueError('product observation must be UTC-aware')
    expected=base_rows[number];observations=value['observations']
    if [str(o['review_id']) for o in observations]!=[r['review_id'] for r in expected]:raise ValueError('product review-ID order/count mismatch')
    records=[]
    for index,(item,base) in enumerate(zip(observations,expected),start=1):
        if item['card_ordinal']!=index:raise ValueError('product card ordinal mismatch')
        if item.get('product_button_label') not in base['product_display_labels']:raise ValueError('product button label not bound to original card')
        dialog=item['dialog_text']
        if not isinstance(dialog,str):raise ValueError('missing raw product dialog')
        fields=defaultdict(set)
        for entry in item['rows']:
            label,raw=(entry['label'],entry['value']) if isinstance(entry,dict) else entry
            if not isinstance(label,str) or not isinstance(raw,str):raise ValueError('invalid product table cell')
            if _normal(label+' '+raw) not in _normal(dialog):raise ValueError('product cells differ from visible dialog')
            key=label.strip().rstrip(':').strip().casefold();clean=raw.strip()
            if key in ('product id','brand','category','category id'):
                fields[key].add(None if clean.casefold() in MISSING else clean)
        conflicts={key for key,values in fields.items() if len(values)>1}
        reasons=['conflicting_'+key.replace(' ','_') for key in sorted(conflicts)]
        selected=lambda key:next(iter(fields[key])) if len(fields[key])==1 else None
        product_id=selected('product id')
        if not product_id:reasons.append('missing_or_conflicting_product_id')
        for link in item['links']:
            linked=urlsplit(link['href'])
            if linked.scheme not in ('http','https') or not linked.netloc:raise ValueError('unsupported product page link')
        status='VISIBLE_SOURCE_PRODUCT_ID' if product_id and not conflicts else 'QUARANTINED_PRODUCT_EVIDENCE'
        records.append({'review_id':base['review_id'],'source_product_id':product_id if status=='VISIBLE_SOURCE_PRODUCT_ID' else None,
                        'source_brand':selected('brand') if status=='VISIBLE_SOURCE_PRODUCT_ID' else None,
                        'source_category':selected('category') if status=='VISIBLE_SOURCE_PRODUCT_ID' else None,
                        'source_category_id':selected('category id') if status=='VISIBLE_SOURCE_PRODUCT_ID' else None,
                        'product_binding_status':status,'quarantine_reasons':reasons,
                        'v2_model_id':None,'v2_sku_id':None,'source_page_number':number,'source_card_ordinal':index,
                        'source_ui_page_sha256':page['sha256'],'product_evidence_sha256':sha256(path),
                        'product_observed_at_utc':value['observed_at_utc']})
    metadata={'page_number':number,'filename':path.name,'sha256':sha256(path),'source_ui_page_sha256':page['sha256'],
              'observations':len(records),'observed_at_utc':value['observed_at_utc'],
              'product_capture_pagination_status':'recorded_and_matches_sealed_page' if 'pagination' in value else 'not_recorded_original_page_hash_bound'}
    return metadata,records


def stage_products(paths, *, ui_run:Path, output_root:Path, run_id:str, catalog_path:Path|None=None, source_kind="bazaarvoice_native_ui_product_dialogs"):
    if not re.fullmatch(r'[A-Za-z0-9_.-]+',run_id) or run_id in ('.','..'):raise ValueError('unsafe enrichment run ID')
    base_manifest,base=_base(ui_run);pages={p['page_number']:p for p in base_manifest['pages']};by_page=defaultdict(list)
    for row in base:by_page[row['page_number']].append(row)
    if not paths or len({p.resolve() for p in paths})!=len(paths):raise ValueError('missing or repeated product paths')
    parsed=sorted(((parse_products(p,pages,by_page,source_kind=source_kind),p) for p in paths),key=lambda item:item[0][0]['page_number'])
    metadata=[item[0][0] for item in parsed]
    if len({p['page_number'] for p in metadata})!=len(metadata):raise ValueError('repeated product page')
    if len({p['filename'] for p in metadata})!=len(metadata):raise ValueError('ambiguous product filenames')
    enriched={row['review_id']:row for item in parsed for row in item[0][1]}
    catalog=defaultdict(list);catalog_meta=None
    if catalog_path:
        headers,rows=csv_rows(catalog_path)
        if 'Product ID' not in headers:raise ValueError('catalog missing Product ID')
        for row in rows:catalog[row['Product ID'].strip()].append(row)
        catalog_meta={'original_filename':catalog_path.name,'sha256':sha256(catalog_path),'row_count':len(rows),'stored_path':'raw/catalog.csv'}
    records=[]
    for original in base:
        record=enriched.get(original['review_id'],{'review_id':original['review_id'],'source_product_id':None,
               'source_brand':None,'source_category':None,'source_category_id':None,'product_binding_status':'MISSING_PRODUCT_CAPTURE',
               'quarantine_reasons':['product_dialog_not_captured'],'v2_model_id':None,'v2_sku_id':None})
        record.update({key:original[key] for key in ('source_moderation_status','ui_last_moderated_date_raw','ui_last_moderated_date')})
        matches=catalog.get(record['source_product_id'],[]) if record['source_product_id'] else []
        record['catalog_binding_status']=('NOT_SUPPLIED' if not catalog_path else 'NO_SOURCE_PRODUCT_ID' if not record['source_product_id'] else 'EXACT_SOURCE_CATALOG_ID' if len(matches)==1 else 'AMBIGUOUS_CATALOG_ID' if matches else 'UNMATCHED_CATALOG_ID')
        record['catalog_labels']={key:matches[0].get(key) for key in ('Product Name','Brand','Category','Model Number')} if len(matches)==1 else None
        record['catalog_binding_approved_as_v2']=False
        records.append(record)
    run=output_root/run_id;run.mkdir(parents=True,exist_ok=False)
    try:
        (run/'raw').mkdir()
        for ((item,_),path) in parsed:
            destination=run/'raw'/item['filename'];shutil.copyfile(path,destination)
            if sha256(destination)!=item['sha256']:raise ValueError('product capture changed during copy')
            destination.chmod(0o444)
        if catalog_path:
            shutil.copyfile(catalog_path,run/catalog_meta['stored_path'])
            if sha256(run/catalog_meta['stored_path'])!=catalog_meta['sha256']:raise ValueError('catalog changed during copy')
        write_jsonl(run/'enrichment.jsonl',records)
        summary={'base_ui_manifest_sha256':sha256(ui_run/'manifest.json'),'base_ui_run_id':base_manifest['run_id'],
                 'base_review_count':len(base),'product_capture_pages':len(metadata),'expected_product_pages':len(pages),
                 'product_capture_pagination_status_counts':dict(Counter(p['product_capture_pagination_status'] for p in metadata)),
                 'product_capture_observations':len(enriched),'all_declared_ui_product_dialogs_captured':len(enriched)==len(base),
                 'binding_status_counts':dict(Counter(r['product_binding_status'] for r in records)),
                 'catalog_binding_counts':dict(Counter(r['catalog_binding_status'] for r in records)),
                 'quarantine_reason_counts':dict(Counter(reason for r in records for reason in r['quarantine_reasons'])),
                 'distinct_visible_product_ids':len({r['source_product_id'] for r in records if r['source_product_id']}),
                 'capture_observed_at_utc_min':min(p['observed_at_utc'] for p in metadata),'capture_observed_at_utc_max':max(p['observed_at_utc'] for p in metadata),
                 'source_moderation_counts':dict(Counter(r['source_moderation_status'] for r in base)),
                 'moderation_scope':'ALL_RECORDED_STATUSES_NOT_PUBLISHED_POPULATION',
                 'submitted_date_quarantine_count':len(base),'approved_v2_mappings':0,'corpora_merged':False,
                 'client_or_historical_completeness_proven':False,'production_write_executed':False}
        write_json(run/'summary.json',summary)
        manifest={'schema_version':1,'run_id':run_id,'base_ui_manifest_sha256':summary['base_ui_manifest_sha256'],
                  'base_ui_run_id':base_manifest['run_id'],'pages':metadata,'catalog':catalog_meta,
                  'outputs_sha256':{name:sha256(run/name) for name in ('enrichment.jsonl','summary.json')}}
        write_json(run/'manifest.json',manifest);(run/'manifest.sha256').write_text(sha256(run/'manifest.json')+'\n')
        if not verify_products(run,ui_run):raise ValueError('enrichment verification failed')
        return summary
    except BaseException:
        shutil.rmtree(run);raise


def verify_products(run,ui_run):
    if not verify_ui(ui_run):return False
    m=json.loads((run/'manifest.json').read_text())
    return (sha256(run/'manifest.json')==(run/'manifest.sha256').read_text().strip()
            and sha256(ui_run/'manifest.json')==m['base_ui_manifest_sha256']
            and all(sha256(run/'raw'/p['filename'])==p['sha256'] for p in m['pages'])
            and (not m['catalog'] or sha256(run/m['catalog']['stored_path'])==m['catalog']['sha256'])
            and all(sha256(run/name)==digest for name,digest in m['outputs_sha256'].items()))


def load_enriched(run,ui_run):
    if not verify_products(run,ui_run):raise ValueError('base or enrichment seal changed')
    _,base=_base(ui_run);addition=[json.loads(line) for line in (run/'enrichment.jsonl').read_text().splitlines()]
    if len(addition)!=len(base) or [r['review_id'] for r in addition]!=[r['review_id'] for r in base]:raise ValueError('enrichment grain mismatch')
    return [{**row,'source_product_id':extra['source_product_id'],'source_brand':extra['source_brand'],
             'source_category':extra['source_category'],'source_category_id':extra['source_category_id'],
             'product_mapping_status':('source_id_bound_v2_mapping_unapproved' if extra['product_binding_status']=='VISIBLE_SOURCE_PRODUCT_ID' else 'source_product_evidence_quarantined'),
             'product_enrichment':extra} for row,extra in zip(base,addition)]


def select_rows(rows, *, date_basis=None,start=None,end_exclusive=None,filters=None):
    if (start or end_exclusive) and date_basis!='ui_displayed_posted_date':raise ValueError('explicit UI displayed-date basis required')
    if date_basis not in (None,'ui_displayed_posted_date'):raise ValueError('unsupported date basis')
    if start and end_exclusive and start>=end_exclusive:raise ValueError('invalid period')
    filters=filters or {}
    if set(filters)-DIMENSIONS:raise ValueError('unapproved filter dimension')
    if any(value is None for value in filters.values()):raise ValueError('unknown source values cannot be selected as approved dimensions')
    return [r for r in rows if (not start or date.fromisoformat(r['ui_displayed_posted_date'])>=start)
            and (not end_exclusive or date.fromisoformat(r['ui_displayed_posted_date'])<end_exclusive)
            and (not (set(filters)&PRODUCT_DIMENSIONS) or r['product_enrichment']['product_binding_status']=='VISIBLE_SOURCE_PRODUCT_ID')
            and all(r[key]==value for key,value in filters.items())]


def metrics(rows):
    n=len(rows);stars=Counter(r['rating'] for r in rows)
    if any(type(r['rating']) is not int or r['rating'] not in range(1,6) for r in rows):raise ValueError('invalid rated cohort')
    share=lambda count:str(Decimal(100)*count/n) if n else None
    return {'observed_review_volume':n if n else None,'average_rating':str(Decimal(sum(r['rating'] for r in rows))/n) if n else None,
            'star_counts':{str(i):stars[i] if n else None for i in range(1,6)},'star_percentages':{str(i):share(stars[i]) for i in range(1,6)},
            'one_star_percentage':share(stars[1]),'one_two_star_percentage':share(stars[1]+stars[2]),
            'four_five_star_percentage':share(stars[4]+stars[5]),'five_star_percentage':share(stars[5]),
            'review_ids':[r['review_id'] for r in rows],'date_basis':'ui_displayed_posted_date_if_filtered',
            'source_moderation_counts':dict(Counter(r['source_moderation_status'] for r in rows)),
            'source_moderation_scope':'ALL_RECORDED_STATUSES_UNLESS_EXPLICITLY_FILTERED',
            'source_product_eligible_volume':sum(r['product_enrichment']['product_binding_status']=='VISIBLE_SOURCE_PRODUCT_ID' for r in rows),
            'complete':False,'coverage':'observed_only' if n else 'unobserved_null'}


def query_products(run,ui_run,**options):return {'filters':options.get('filters',{}),**metrics(select_rows(load_enriched(run,ui_run),**options))}


def monthly_products(run,ui_run,*,start,end_exclusive,filters=None):
    if start>=end_exclusive:raise ValueError('invalid period')
    rows=load_enriched(run,ui_run);result=[];cursor=start
    while cursor<end_exclusive:
        following=date(cursor.year+(cursor.month==12),cursor.month%12+1,1);end=min(following,end_exclusive)
        result.append({'start':cursor.isoformat(),'end_exclusive':end.isoformat(),**metrics(select_rows(rows,date_basis='ui_displayed_posted_date',start=cursor,end_exclusive=end,filters=filters))})
        cursor=end
    return result


def compare_periods(run,ui_run,*,periods,filters=None):
    rows=load_enriched(run,ui_run)
    return {'interpretation':'descriptive_only_no_causality','periods':[{'start':start.isoformat(),'end_exclusive':end.isoformat(),**metrics(select_rows(rows,date_basis='ui_displayed_posted_date',start=start,end_exclusive=end,filters=filters))} for start,end in periods]}


def drillthrough_product(run,ui_run,review_id):
    rows=load_enriched(run,ui_run);row=next((r for r in rows if r['review_id']==review_id),None)
    if row is None:raise KeyError('unknown UI Review ID')
    extra=row['product_enrichment'];raw=None
    if 'source_page_number' in extra:
        manifest=json.loads((run/'manifest.json').read_text());page=next(p for p in manifest['pages'] if p['page_number']==extra['source_page_number'])
        raw=json.loads((run/'raw'/page['filename']).read_text())['observations'][extra['source_card_ordinal']-1]
        if str(raw['review_id'])!=review_id:raise ValueError('product drillthrough ID changed')
    return {'review':row,'raw_product_observation':raw,'local_sensitive_do_not_commit':True}


def safe_aggregate(value):
    if isinstance(value,dict):return {k:safe_aggregate(v) for k,v in value.items() if k!='review_ids'}
    if isinstance(value,list):return [safe_aggregate(v) for v in value]
    return value
