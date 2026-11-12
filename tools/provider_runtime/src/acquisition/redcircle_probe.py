"""Offline RedCircle response audit. No HTTP client, credentials, or ingestion.

Official schema: docs.trajectdata.com/redcircleapi/target-product-data-api/
parameters/reviews and results/reviews, inspected 2026-11-03. A schema match,
request echo, or trial response does not establish commercial/source rights.
"""
from __future__ import annotations
from collections import Counter
from datetime import date, datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
from urllib.parse import urlsplit,parse_qs

MAX_BYTES=10*1024*1024
SORTS={'most_relevant','most_helpful','newest_to_oldest','oldest_to_newest','high_to_low_rating','low_to_high_rating'}
PARAMETERS_DOC='https://docs.trajectdata.com/redcircleapi/target-product-data-api/parameters/reviews'
RESULTS_DOC='https://docs.trajectdata.com/redcircleapi/target-product-data-api/results/reviews'


def _number(value):
    return isinstance(value,str) and bool(re.fullmatch(r'[1-9][0-9]*',value))


def _page(value):
    return type(value) is int and value>0 or isinstance(value,str) and bool(re.fullmatch(r'[1-9][0-9]*',value))


def _review_id(value):
    return isinstance(value,str) and bool(re.fullmatch(r'[0-9a-fA-F]{8}-(?:[0-9a-fA-F]{4}-){3}[0-9a-fA-F]{12}',value))


def _day(value):
    if not isinstance(value,str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?Z',value):return None
    try:
        result=datetime.fromisoformat(value.replace('Z','+00:00'))
        return result.date() if result<=datetime.now(timezone.utc) else None
    except ValueError:return None


def audit_payload(payload, *, tcin, sort_by, page=1, http_status=200):
    """Describe one saved response without creating a review batch or IDs."""
    if not _number(tcin):raise ValueError('expected tcin must be a literal positive numeric string')
    if sort_by not in SORTS:raise ValueError('sort_by is not a documented RedCircle review sort')
    if type(page) is not int or page<1:raise ValueError('page must be a positive integer')
    if type(http_status) is not int:raise ValueError('http_status must be an integer')
    errors=[];warnings=[]
    report={'state':'NOT_SOURCE_QUALIFIED','provider':'RedCircle','evaluation_only':True,'network_requests':0,
            'ingested_observations':0,'promoted_observations':0,'production_evidence_eligible':False,
            'commercial_use_rights_verified':False,'source_automation_permission_verified':False,
            'expected':{'tcin':tcin,'sort_by':sort_by,'page':page},
            'http_status':http_status,'demo':None,'errors':errors,'warnings':warnings,
            'docs':[PARAMETERS_DOC,RESULTS_DOC],
            'identity_semantics':'Provider-reported Target review IDs; no independent retailer ID or syndication crosswalk validation.',
            'date_semantics':'Explicit provider UTC timestamps retained in original evidence; original submission/publication equivalence unverified.',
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
    if params.get('tcin')!=tcin:errors.append('REQUEST_ITEM_ID_MISMATCH')
    if params.get('sort_by')!=sort_by:errors.append('REQUEST_SORT_MISMATCH_OR_UNCONFIRMED')
    requested_page=params.get('page',1)
    if not _page(requested_page) or int(requested_page)!=page:errors.append('REQUEST_PAGE_MISMATCH')
    if params.get('max_page') is not None:errors.append('MULTIPAGE_RESPONSE_OUTSIDE_ONE_PAGE_EVALUATION')
    if any(params.get(k) is not None for k in ('url','dpci','gtin')):errors.append('ALTERNATE_PRODUCT_SELECTOR_NOT_ALLOWED')
    current=pagination.get('current_page') if isinstance(pagination,dict) else None
    if type(current) is not int or current!=page:errors.append('RESPONSE_PAGE_MISMATCH_OR_MISSING')
    product=payload.get('product')
    if product is not None:
        if not isinstance(product,dict):errors.append('MALFORMED_PRODUCT_CONTEXT')
        elif product.get('tcin') is not None and product['tcin']!=tcin:errors.append('RETURNED_PRODUCT_ID_MISMATCH')
    metadata_match=None
    if isinstance(metadata,dict) and 'target_url' in metadata:
        try:
            target=urlsplit(metadata['target_url'])
            metadata_match=(target.scheme=='https' and target.hostname in ('www.target.com','target.com')
                            and target.port in (None,443) and not target.username and not target.password
                            and not target.query and not target.fragment
                            and target.path.startswith('/p/') and target.path.rstrip('/').endswith('/A-'+tcin))
        except (ValueError,TypeError):metadata_match=False
        if not metadata_match:errors.append('METADATA_PRODUCT_URL_MISMATCH')
    else:warnings.append('INDEPENDENT_PRODUCT_URL_CONTEXT_NOT_PROVIDED')
    report['product_context']={'request_tcin_matches':params.get('tcin')==tcin,
                               'metadata_url_tcin_matches':metadata_match,
                               'independent_product_identity_verified':False,
                               'attribution_basis':'Provider request echo only; no reviewed-variant crosswalk established.'}
    # A correctly bound, empty provider envelope is a held listing, not zero reviews.
    report['incomplete_listing_verified'] = (http_status == 200 and isinstance(info,dict) and info.get('success') is True
        and page == 1 and params.get('type') == 'reviews' and params.get('tcin') == tcin
        and params.get('sort_by') == sort_by and str(params.get('page')) == '1'
        and metadata_match is True and set(payload) == {'request_info','request_parameters','request_metadata'}
        and set(params) == {'type','tcin','sort_by','page'})
    report['sort_contract_note']='newest_to_oldest accepted by observed provider responses; current parameter documentation still lists most_recent.'
    reviews=payload.get('reviews')
    if not isinstance(reviews,list):errors.append('REVIEWS_ARRAY_MISSING');reviews=[]
    if len(reviews)>1000:errors.append('RESPONSE_EXCEEDS_BOUNDED_PAGE_REVIEW_LIMIT');reviews=[]
    totals=Counter(rows=len(reviews),with_review_id=0,with_valid_date=0,dated_2026=0,with_title_string=0,with_body_string=0,
                   body_missing=0,body_null=0,written=0,explicit_empty_body=0,valid_rating=0,external_source=0,
                   source_provenance_declared=0,syndication_source_declared=0,valid_schema_rows=0)
    ids=[];row_issues=[]
    for n,row in enumerate(reviews,1):
        issue=[]
        if not isinstance(row,dict):row_issues.append({'row_number':n,'issues':['ROW_NOT_OBJECT']});continue
        if _review_id(row.get('id')):totals['with_review_id']+=1;ids.append(row['id'])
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
            if isinstance(source.get('syndication_source'),str) and source['syndication_source'].strip():totals['syndication_source_declared']+=1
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
    report['schema_usable_for_evaluation']=not errors and not row_issues and bool(reviews)
    report['aggregate_totals_not_counted_as_observations']=True
    return report

