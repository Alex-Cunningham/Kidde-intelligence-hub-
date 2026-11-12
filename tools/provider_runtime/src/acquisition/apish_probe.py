"""Offline audit of observed API.SH Lowe's response contract; no ingestion.

Contract supplied from authenticated evaluation on 2026-11-03. Raw UUID and
legacy identifiers remain distinct; neither is promoted to a canonical key.
"""
from collections import Counter
from urllib.parse import urlsplit
from .redcircle_probe import _number, _review_id, _day


def _legacy(value):
    return (type(value) is int and value>0) or _number(value)


def audit_payload(payload, *, product_id, sort_by='newest', page=1, http_status=200):
    if not _number(product_id):raise ValueError('product_id must be a literal positive numeric string')
    if sort_by!='newest':raise ValueError('only observed newest sort is enabled')
    if type(page) is not int or page<1:raise ValueError('page must be a positive integer')
    if type(http_status) is not int:raise ValueError('http_status must be an integer')
    errors=[];warnings=[]
    report={'state':'NOT_SOURCE_QUALIFIED','provider':'API.SH','evaluation_only':True,'network_requests':0,
            'ingested_observations':0,'promoted_observations':0,'production_evidence_eligible':False,
            'commercial_use_rights_verified':False,'source_automation_permission_verified':False,
            'expected':{'product_id':product_id,'sort_by':sort_by,'page':page},'http_status':http_status,
            'demo':None,'errors':errors,'warnings':warnings,'schema_usable_for_evaluation':False,
            'identity_semantics':'Provider UUID and legacy ID preserved separately; no canonical ID or syndication crosswalk selected.',
            'literal_text_fidelity_verified':False,'own_reviewed_product_identity_verified':False,
            'coverage':'One response only; no completeness claim.','aggregate_totals_not_counted_as_observations':True}
    if http_status!=200:errors.append('HTTP_REQUEST_FAILED')
    if not isinstance(payload,dict):errors.append('MALFORMED_RESPONSE_OBJECT');return report
    if payload.get('error') or payload.get('success') is False:errors.append('PROVIDER_ERROR_OR_QUOTA_FAILURE')
    if 'demo' in payload:
        if type(payload['demo']) is not bool:errors.append('INVALID_DEMO_FLAG')
        else:report['demo']=payload['demo']
        if payload['demo'] is True:errors.append('DEMO_NOT_PRODUCTION_EVIDENCE')
    if payload.get('id')!=product_id:errors.append('PRODUCT_ID_MISMATCH')
    if type(payload.get('page')) is not int or payload['page']!=page:errors.append('PAGE_MISMATCH')
    if payload.get('sort')!=sort_by:errors.append('SORT_MISMATCH')
    try:
        url=urlsplit(payload.get('url',''))
        url_match=(url.scheme=='https' and url.hostname in ('www.lowes.com','lowes.com') and url.port in (None,443)
                   and not url.username and not url.password and not url.query and not url.fragment
                   and url.path.startswith('/pd/') and url.path.rstrip('/').endswith('/'+product_id))
    except (ValueError,TypeError):url_match=False
    if not url_match:errors.append('PRODUCT_URL_MISMATCH')
    report['product_context']={'response_product_matches':payload.get('id')==product_id,'metadata_url_product_matches':url_match}
    report['empty_listing_verified']=(http_status==200 and not errors and page==1
        and payload.get('reviews')==[] and type(payload.get('total')) is int and payload['total']==0
        and type(payload.get('count')) is int and payload['count']==0
        and 'next_page' in payload and payload['next_page'] is None)
    rows=payload.get('reviews')
    if not isinstance(rows,list):errors.append('REVIEWS_ARRAY_MISSING');rows=[]
    if len(rows)>1000:errors.append('RESPONSE_TOO_MANY_ROWS');rows=[]
    if type(payload.get('count')) is not int or payload['count']!=len(rows):errors.append('COUNT_MISMATCH')
    next_page=payload.get('next_page')
    if next_page is not None and (type(next_page) is not int or next_page!=page+1):errors.append('INVALID_NEXT_PAGE')
    report['next_page']=next_page if type(next_page) is int else None
    totals=Counter(rows=len(rows),with_review_id=0,with_legacy_id=0,with_valid_date=0,dated_2026=0,
                   with_title_string=0,with_body_string=0,body_missing=0,body_null=0,written=0,
                   explicit_empty_body=0,valid_rating=0,external_source=0,source_provenance_declared=0,
                   explicit_rating_only_true=0,null_text_not_rating_only=0,raw_fields_match=0,valid_schema_rows=0)
    ids=[];legacy_ids=[];issues=[]
    for n,row in enumerate(rows,1):
        issue=[];mismatches=[]
        if not isinstance(row,dict):issues.append({'row_number':n,'issues':['ROW_NOT_OBJECT']});continue
        if _review_id(row.get('id')):totals['with_review_id']+=1;ids.append(row['id'])
        else:issue.append('REVIEW_UUID_INVALID')
        if _legacy(row.get('legacy_id')):totals['with_legacy_id']+=1;legacy_ids.append(str(row['legacy_id']))
        else:issue.append('LEGACY_ID_INVALID')
        date=_day(row.get('date'))
        if date:totals['with_valid_date']+=1;totals['dated_2026']+=date.year==2026
        else:issue.append('SOURCE_DATE_INVALID')
        if isinstance(row.get('title'),str):totals['with_title_string']+=1
        elif row.get('title') is not None:issue.append('TITLE_INVALID')
        if 'text' not in row:totals['body_missing']+=1
        elif row['text'] is None:totals['body_null']+=1
        elif isinstance(row['text'],str):
            totals['with_body_string']+=1;totals['written']+=bool(row['text'].strip());totals['explicit_empty_body']+=not bool(row['text'].strip())
        else:issue.append('TEXT_INVALID')
        if type(row.get('rating')) in (int,float) and row['rating'] in (1,2,3,4,5):totals['valid_rating']+=1
        else:issue.append('RATING_INVALID')
        if type(row.get('syndicated')) is bool:
            totals['source_provenance_declared']+=1;totals['external_source']+=row['syndicated']
        else:issue.append('SYNDICATION_FLAG_INVALID')
        if row.get('source') is not None and not isinstance(row['source'],str):issue.append('SOURCE_INVALID')
        raw=row.get('raw')
        if not isinstance(raw,dict):issue.append('RAW_OBJECT_MISSING')
        else:
            mismatches=[]
            for public,original in [('id','id'),('date','submissionTime'),('text','reviewText'),('title','title')]:
                if public not in row or original not in raw or row[public]!=raw[original]:mismatches.append(public)
            if not _legacy(raw.get('legacyId')) or str(raw.get('legacyId'))!=str(row.get('legacy_id')):mismatches.append('legacy_id')
            if str(raw.get('productId'))!=product_id:mismatches.append('product_id')
            if mismatches:issue.append('NORMALIZED_RAW_FIELDS_DISAGREE')
            else:totals['raw_fields_match']+=1
            if raw.get('isRatingsOnly') is True:totals['explicit_rating_only_true']+=1
            if row.get('text') is None and raw.get('isRatingsOnly') is False:totals['null_text_not_rating_only']+=1
        if issue:
            entry={'row_number':n,'issues':issue}
            if mismatches:entry['mismatch_fields']=mismatches
            issues.append(entry)
        else:totals['valid_schema_rows']+=1
    duplicates=len(ids)-len(set(ids));legacy_duplicates=len(legacy_ids)-len(set(legacy_ids))
    if duplicates or legacy_duplicates:errors.append('DUPLICATE_REVIEW_IDENTITIES')
    if issues:warnings.append('ROW_SCHEMA_ISSUES_PRESENT')
    if totals['body_null'] or totals['body_missing']:warnings.append('MISSING_TEXT_NOT_CLASSIFIED_AS_RATING_ONLY')
    warnings.extend(['COMMERCIAL_RIGHTS_NOT_VERIFIED','RETAILER_LITERAL_FIDELITY_AND_ID_CROSSWALK_UNVERIFIED'])
    report['counts']={**dict(totals),'unique_reported_review_ids':len(set(ids)),'duplicate_review_ids':duplicates,
                      'unique_legacy_ids':len(set(legacy_ids)),'duplicate_legacy_ids':legacy_duplicates}
    report['row_issues']=issues
    report['schema_usable_for_evaluation']=not errors and not issues and bool(rows)
    return report
