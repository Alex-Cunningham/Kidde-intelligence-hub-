"""Offline BlueCart response audit. No HTTP client, credentials, or ingestion.

Official schema: docs.trajectdata.com/bluecartapi/walmart-product-data-api/
parameters/reviews and results/reviews, inspected 2026-11-03. A schema match,
request echo, or trial response does not establish commercial/source rights.
"""
from __future__ import annotations
from collections import Counter
from datetime import date
import hashlib
import json
import os
from pathlib import Path
import re
from urllib.parse import urlsplit,parse_qs

MAX_BYTES=10*1024*1024
SORTS={'most_relevant','most_helpful','newest_to_oldest','oldest_to_newest','high_to_low_rating','low_to_high_rating'}
PARAMETERS_DOC='https://docs.trajectdata.com/bluecartapi/walmart-product-data-api/parameters/reviews'
RESULTS_DOC='https://docs.trajectdata.com/bluecartapi/walmart-product-data-api/results/reviews'


def _number(value):
    return isinstance(value,str) and bool(re.fullmatch(r'[1-9][0-9]*',value))


def _page(value):
    return type(value) is int and value>0 or isinstance(value,str) and bool(re.fullmatch(r'[1-9][0-9]*',value))


def _day(value):
    if not isinstance(value,str) or not re.fullmatch(r'\d{1,2}/\d{1,2}/\d{4}',value):return None
    try:
        month,day,year=map(int,value.split('/'));return date(year,month,day)
    except ValueError:return None


def _url_item(value):
    if not isinstance(value,str):return None
    try:u=urlsplit(value)
    except ValueError:return None
    if u.scheme!='https' or u.hostname not in ('www.walmart.com','walmart.com') or u.username or u.password or u.query or u.fragment:return None
    parts=[part for part in u.path.split('/') if part]
    if len(parts)>=2 and parts[0]=='ip' and _number(parts[-1]):return parts[-1]
    return None


def explicit_empty_result(payload, *, item_id, sort_by, page=1):
    """Recognize only an exact, authenticated zero-review provider response."""
    if not isinstance(payload, dict) or page != 1:return False
    info=payload.get('request_info');params=payload.get('request_parameters')
    meta=payload.get('request_metadata');pg=payload.get('pagination');summary=payload.get('summary');product=payload.get('product')
    if not all(isinstance(x,dict) for x in (info,params,meta,pg,summary,product)):return False
    return (info.get('success') is True and info.get('demo') is not True
        and params.get('type')=='reviews' and params.get('item_id')==item_id
        and params.get('sort_by')==sort_by and _page(params.get('page',1))
        and int(params.get('page',1))==1 and params.get('max_page') is None
        and params.get('walmart_domain','walmart.com')=='walmart.com'
        and _url_item(meta.get('walmart_url'))==item_id
        and isinstance(product.get('title'),str) and bool(product['title'].strip())
        and product.get('item_id',item_id)==item_id
        and type(summary.get('total_reviews')) is int and summary['total_reviews']==0
        and type(pg.get('total_pages')) is int and pg['total_pages']==0
        and isinstance(pg.get('last_page'),dict)
        and type(pg['last_page'].get('page')) is int and pg['last_page']['page']==0
        and ('current' not in pg or (isinstance(pg['current'],dict)
             and type(pg['current'].get('page')) is int and pg['current']['page']==1))
        and pg.get('next') in (None,{}) and payload.get('reviews',[])==[])


def incomplete_listing_result(payload, *, item_id, sort_by, page=1):
    """Identify a bound empty provider envelope; never evidence of zero reviews."""
    if not isinstance(payload,dict) or page != 1:return False
    info=payload.get('request_info');params=payload.get('request_parameters')
    meta=payload.get('request_metadata');pg=payload.get('pagination')
    if not all(isinstance(x,dict) for x in (info,params,meta,pg)):return False
    return (info.get('success') is True and info.get('demo') in (None,False)
        and params.get('type')=='reviews' and params.get('item_id')==item_id
        and params.get('sort_by')==sort_by and _page(params.get('page',1))
        and int(params.get('page',1))==1 and params.get('max_page') is None
        and params.get('walmart_domain','walmart.com')=='walmart.com'
        and _url_item(meta.get('walmart_url'))==item_id
        and 'product' not in payload
        and ('summary' not in payload or (isinstance(payload['summary'],dict)
             and type(payload['summary'].get('total_reviews')) is int
             and payload['summary']['total_reviews']==0
             and isinstance(payload['summary'].get('rating_breakdown'),dict)
             and all(type(v) is int and v==0 for v in payload['summary']['rating_breakdown'].values())))
        and 'reviews' not in payload and 'current' not in pg
        and type(pg.get('total_pages')) is int and pg['total_pages']==0
        and isinstance(pg.get('last_page'),dict)
        and type(pg['last_page'].get('page')) is int and pg['last_page']['page']==0
        and pg.get('next') in (None,{}))


def audit_payload(payload, *, item_id, sort_by, page=1, http_status=200):
    """Describe one saved response without creating a review batch or IDs."""
    if not _number(item_id):raise ValueError('expected item_id must be a literal positive numeric string')
    if sort_by not in SORTS:raise ValueError('sort_by is not a documented BlueCart review sort')
    if type(page) is not int or page<1:raise ValueError('page must be a positive integer')
    if type(http_status) is not int:raise ValueError('http_status must be an integer')
    errors=[];warnings=[]
    report={'state':'NOT_SOURCE_QUALIFIED','provider':'BlueCart','evaluation_only':True,'network_requests':0,
            'ingested_observations':0,'promoted_observations':0,'production_evidence_eligible':False,
            'commercial_use_rights_verified':False,'source_automation_permission_verified':False,
            'expected':{'item_id':item_id,'sort_by':sort_by,'page':page},
            'http_status':http_status,'demo':None,'errors':errors,'warnings':warnings,
            'docs':[PARAMETERS_DOC,RESULTS_DOC],
            'identity_semantics':'Provider-reported Walmart review IDs; no independent retailer ID or syndication crosswalk validation.',
            'date_semantics':'Provider date strings interpreted only as documented US month/day/year; original submission/publication equivalence and timezone unverified.',
            'literal_text_fidelity_verified':False,'own_reviewed_product_identity_verified':False,
            'coverage':'One saved response only; no completeness or available 2026 volume established.'}
    if not isinstance(payload,dict):
        errors.append('MALFORMED_RESPONSE_OBJECT');report['schema_usable_for_evaluation']=False;return report
    info=payload.get('request_info')
    if http_status!=200:errors.append('HTTP_REQUEST_FAILED')
    if not isinstance(info,dict) or info.get('success') is not True:errors.append('PROVIDER_ERROR_OR_QUOTA_FAILURE')
    if isinstance(info,dict):
        demo=info.get('demo')
        if demo is not None and type(demo) is not bool:errors.append('INVALID_DEMO_FLAG')
        report['demo']=demo if type(demo) is bool else None
        if demo is True:warnings.append('DEMO_RESPONSE_NOT_PRODUCTION_EVIDENCE')
        if 'demo' not in info:warnings.append('DEMO_STATUS_NOT_EXPLICITLY_DECLARED')
    params=payload.get('request_parameters')
    metadata=payload.get('request_metadata')
    pagination=payload.get('pagination')
    if not isinstance(params,dict):errors.append('REQUEST_PARAMETERS_MISSING');params={}
    if params.get('type')!='reviews':errors.append('WRONG_RESPONSE_TYPE')
    if params.get('item_id')!=item_id:errors.append('REQUEST_ITEM_ID_MISMATCH')
    if params.get('sort_by')!=sort_by:errors.append('REQUEST_SORT_MISMATCH_OR_UNCONFIRMED')
    requested_page=params.get('page',1)
    if not _page(requested_page) or int(requested_page)!=page:errors.append('REQUEST_PAGE_MISMATCH')
    if params.get('max_page') is not None:errors.append('MULTIPAGE_RESPONSE_OUTSIDE_ONE_PAGE_EVALUATION')
    if params.get('walmart_domain','walmart.com')!='walmart.com':errors.append('UNSUPPORTED_RETAILER_DOMAIN')
    url_item=_url_item(metadata.get('walmart_url')) if isinstance(metadata,dict) else None
    if url_item!=item_id:errors.append('METADATA_PRODUCT_URL_MISMATCH_OR_MISSING')
    empty=explicit_empty_result(payload,item_id=item_id,sort_by=sort_by,page=page) and http_status==200
    report['empty_result_verified']=empty
    report['incomplete_listing_verified']=(http_status==200 and incomplete_listing_result(payload,item_id=item_id,sort_by=sort_by,page=page))
    current=pagination.get('current',{}).get('page') if isinstance(pagination,dict) and isinstance(pagination.get('current'),dict) else None
    if not empty and (type(current) is not int or current!=page):errors.append('RESPONSE_PAGE_MISMATCH_OR_MISSING')
    product=payload.get('product')
    if not isinstance(product,dict):errors.append('PRODUCT_CONTEXT_MISSING');product={}
    product_id=product.get('item_id')
    if product_id is not None and product_id!=item_id:errors.append('RETURNED_PRODUCT_ID_MISMATCH')
    report['product_context']={'request_item_matches':params.get('item_id')==item_id,'metadata_url_item_matches':url_item==item_id,
                               'explicit_returned_item_id_matches':product_id==item_id if product_id is not None else None,
                               'product_title_present':isinstance(product.get('title'),str) and bool(product['title'].strip())}
    reviews=payload.get('reviews',[] if empty else None)
    if not isinstance(reviews,list):errors.append('REVIEWS_ARRAY_MISSING');reviews=[]
    if len(reviews)>1000:errors.append('RESPONSE_EXCEEDS_BOUNDED_PAGE_REVIEW_LIMIT');reviews=[]
    totals=Counter(rows=len(reviews),with_review_id=0,with_valid_date=0,dated_2026=0,with_title_string=0,with_body_string=0,
                   body_missing=0,body_null=0,written=0,explicit_empty_body=0,valid_rating=0,external_source=0,
                   source_provenance_declared=0,valid_schema_rows=0)
    ids=[];row_issues=[]
    for n,row in enumerate(reviews,1):
        issue=[]
        if not isinstance(row,dict):row_issues.append({'row_number':n,'issues':['ROW_NOT_OBJECT']});continue
        if _number(row.get('id')):totals['with_review_id']+=1;ids.append(row['id'])
        else:issue.append('REVIEW_ID_MISSING_OR_INVALID')
        parsed=_day(row.get('date'))
        if parsed and parsed<=date.today():totals['with_valid_date']+=1;totals['dated_2026']+=parsed.year==2026
        else:issue.append('SOURCE_DATE_MISSING_INVALID_OR_FUTURE')
        if isinstance(row.get('title'),str):totals['with_title_string']+=1
        elif row.get('title') is not None:issue.append('TITLE_NOT_STRING')
        if 'body' not in row:totals['body_missing']+=1
        elif row['body'] is None:totals['body_null']+=1
        elif isinstance(row['body'],str):
            totals['with_body_string']+=1;totals['written']+=bool(row['body'].strip());totals['explicit_empty_body']+=not bool(row['body'].strip())
        else:issue.append('BODY_NOT_STRING_OR_NULL')
        rating=row.get('rating')
        if type(rating) in (int,float) and rating in (1,2,3,4,5):totals['valid_rating']+=1
        else:issue.append('RATING_INVALID')
        source=row.get('source')
        if isinstance(source,dict) and type(source.get('is_external_source')) is bool:
            totals['source_provenance_declared']+=1
            if source['is_external_source']:
                totals['external_source']+=1
                if not isinstance(source.get('external_source'),str) or not source['external_source'].strip():issue.append('EXTERNAL_SOURCE_NAME_MISSING')
        else:issue.append('SOURCE_PROVENANCE_UNDECLARED')
        if issue:row_issues.append({'row_number':n,'issues':issue})
        else:totals['valid_schema_rows']+=1
    duplicates=sum(count-1 for count in Counter(ids).values())
    if duplicates:errors.append('DUPLICATE_REVIEW_IDS_IN_RESPONSE')
    if row_issues:warnings.append('ROW_SCHEMA_ISSUES_PRESENT')
    if not reviews:warnings.append('NO_REVIEW_ROWS_OBSERVED')
    if totals['body_missing'] or totals['body_null']:warnings.append('MISSING_BODY_IS_NOT_PROOF_OF_RATING_ONLY_OBSERVATION')
    warnings.extend(['COMMERCIAL_RIGHTS_NOT_VERIFIED','PROVIDER_APPLICATION_PERMISSION_NOT_VERIFIED','RETAILER_LITERAL_FIDELITY_AND_OWN_PRODUCT_ATTRIBUTION_UNVERIFIED'])
    report['counts']={**dict(totals),'unique_reported_review_ids':len(set(ids)),'duplicate_review_ids':duplicates}
    report['row_issues']=row_issues
    report['schema_usable_for_evaluation']=not errors and not row_issues and (bool(reviews) or empty)
    report['aggregate_totals_not_counted_as_observations']=True
    return report


def _private_write(path,content):
    fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
    with os.fdopen(fd,'wb') as handle:handle.write(content);handle.flush();os.fsync(handle.fileno())


def audit_saved_response(path, expected_sha256, *, item_id, sort_by, page=1, http_status=200, response_index=None, output_dir=None):
    """Audit supplied bytes, optionally retaining a private copy; never fetch URLs.

    response_index selects an explicit record in an existing research envelope.
    Such an envelope preserves parsed response evidence, not original HTTP bytes.
    """
    source=Path(path)
    if source.stat().st_size>MAX_BYTES:raise ValueError('saved evaluation evidence exceeds10MiB')
    raw=source.read_bytes()
    if len(raw)>MAX_BYTES or hashlib.sha256(raw).hexdigest()!=expected_sha256:raise ValueError('saved response evidence hash mismatch')
    try:document=json.loads(raw)
    except (ValueError,UnicodeError) as exc:raise ValueError('saved response is not valid JSON') from exc
    payload=document;evidence_kind='Supplied response JSON bytes; HTTP transport not independently verified'
    if response_index is not None:
        if type(response_index) is not int or not isinstance(document,list) or not 0<=response_index<len(document):raise ValueError('explicit response index does not select an evidence envelope')
        envelope=document[response_index]
        if not isinstance(envelope,dict) or not isinstance(envelope.get('response'),dict):raise ValueError('selected envelope lacks a response object')
        endpoint=urlsplit(envelope.get('url',''))
        if endpoint.scheme!='https' or endpoint.hostname!='api.bluecartapi.com' or endpoint.path!='/request' or endpoint.username or endpoint.password or endpoint.fragment:raise ValueError('selected envelope is not a BlueCart request record')
        query=parse_qs(endpoint.query)
        if query.get('type')!=['reviews'] or query.get('item_id')!=[item_id] or query.get('sort_by')!=[sort_by] or query.get('page',['1'])!=[str(page)]:raise ValueError('saved request parameters differ from explicit evaluation target')
        payload=envelope['response'];http_status=envelope.get('status')
        evidence_kind='Saved parsed-response envelope; original HTTP response bytes unavailable'
    report=audit_payload(payload,item_id=item_id,sort_by=sort_by,page=page,http_status=http_status)
    report['evidence']={'saved_file_sha256':expected_sha256,'saved_bytes':len(raw),'kind':evidence_kind,'response_index':response_index,'original_http_bytes_verified':False}
    if output_dir is not None:
        out=Path(output_dir)
        if out.exists():raise ValueError('evaluation output directory must be new')
        out.mkdir(parents=True,mode=0o700)
        _private_write(out/'provider-response.json',raw)
        _private_write(out/'evaluation.json',(json.dumps(report,indent=2,ensure_ascii=False)+'\n').encode())
        report['private_copy_directory']=str(out.resolve())
    return report
