"""Offline Best Buy API.SH observed response audit. No canonical ID promotion."""
from collections import Counter
from datetime import datetime,timezone
import re
from urllib.parse import urlsplit
from .redcircle_probe import _number,_review_id


def _timestamp(value):
    if not isinstance(value,str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?(?:Z|[+-]\d{2}:\d{2})',value):return None
    try:
        result=datetime.fromisoformat(value.replace('Z','+00:00'))
        return result if result<=datetime.now(timezone.utc) else None
    except ValueError:return None


def audit_payload(payload, *, sku, page=1, sort_by='newest', http_status=200):
    if not _number(sku):raise ValueError('sku must be a literal positive numeric string')
    if sort_by!='newest':raise ValueError('only observed newest sort enabled')
    if type(page) is not int or page<1:raise ValueError('page must be a positive integer')
    if type(http_status) is not int:raise ValueError('http_status must be an integer')
    errors=[];warnings=[]
    report={'state':'NOT_SOURCE_QUALIFIED','provider':'API.SH Best Buy','evaluation_only':True,
            'network_requests':0,'ingested_observations':0,'promoted_observations':0,'production_evidence_eligible':False,
            'commercial_use_rights_verified':False,'source_automation_permission_verified':False,
            'expected':{'sku':sku,'page':page,'sort_by':sort_by},'http_status':http_status,'demo':None,
            'errors':errors,'warnings':warnings,'schema_usable_for_evaluation':False,
            'identity_semantics':'UUID and numeric comment-URL review identifier retained separately; no canonical crosswalk established.',
            'syndication_verified':False,'literal_text_fidelity_verified':False,'own_reviewed_product_identity_verified':False,
            'coverage':'One response only; request SKU does not prove each review own-product attribution.',
            'aggregate_totals_not_counted_as_observations':True}
    if http_status!=200:errors.append('HTTP_REQUEST_FAILED')
    if not isinstance(payload,dict):errors.append('MALFORMED_RESPONSE_OBJECT');return report
    if http_status==404 and page==1 and payload=={'success':False,'error':'no reviews for this sku','credits_used':1}:
        report['no_reviews_listing_response']=True
        errors.append('EMPTY_LISTING_RESULT')
        return report
    if payload.get('error') or payload.get('success') is False:errors.append('PROVIDER_ERROR_OR_QUOTA_FAILURE')
    if payload.get('demo') is True:report['demo']=True;errors.append('DEMO_RESPONSE_REJECTED')
    if payload.get('sku')!=sku:errors.append('PRODUCT_SKU_MISMATCH')
    if type(payload.get('page')) is not int or payload['page']!=page:errors.append('PAGE_MISMATCH')
    filters=payload.get('applied_filters')
    if not isinstance(filters,dict) or filters.get('sort')!=sort_by:errors.append('SORT_MISMATCH')
    if isinstance(filters,dict) and any(filters.get(k) is not None for k in ('rating','verified_purchase')):errors.append('UNREQUESTED_REVIEW_FILTER')
    total=payload.get('total_results');pages=payload.get('total_pages');next_page=payload.get('next_page')
    if type(total) is not int or total<0:errors.append('INVALID_TOTAL_RESULTS')
    if type(pages) is not int or pages<page:errors.append('INVALID_TOTAL_PAGES')
    if next_page is not None and (type(next_page) is not int or next_page!=page+1 or type(pages) is not int or next_page>pages):errors.append('INVALID_NEXT_PAGE')
    report['next_page']=next_page if type(next_page) is int else None
    raw_page=payload.get('raw')
    if not isinstance(raw_page,dict) or any(raw_page.get(k)!=v for k,v in [('currentPage',page),('totalPages',pages),('totalResults',total)]):errors.append('RAW_PAGE_CONTEXT_MISMATCH')
    rows=payload.get('reviews')
    if not isinstance(rows,list):errors.append('REVIEWS_ARRAY_MISSING');rows=[]
    if len(rows)>1000:errors.append('RESPONSE_TOO_MANY_ROWS');rows=[]
    counts=Counter(rows=len(rows),with_review_id=0,with_valid_date=0,dated_2026=0,with_title_string=0,
                   with_body_string=0,body_missing=0,body_null=0,written=0,explicit_empty_body=0,valid_rating=0,
                   with_comment_url_review_id=0,explicit_review_sku=0,badges_present=0,raw_fields_match=0,valid_schema_rows=0)
    ids=[];comment_ids=[];issues=[]
    for index,row in enumerate(rows,1):
        problem=[]
        if not isinstance(row,dict):issues.append({'row_number':index,'issues':['ROW_NOT_OBJECT']});continue
        if _review_id(row.get('id')):counts['with_review_id']+=1;ids.append(row['id'])
        else:problem.append('REVIEW_UUID_INVALID')
        stamp=_timestamp(row.get('submitted'))
        if stamp:counts['with_valid_date']+=1;counts['dated_2026']+=stamp.year==2026
        else:problem.append('SOURCE_TIMESTAMP_INVALID')
        if isinstance(row.get('title'),str):counts['with_title_string']+=1
        elif row.get('title') is not None:problem.append('TITLE_INVALID')
        if 'text' not in row:counts['body_missing']+=1
        elif row['text'] is None:counts['body_null']+=1
        elif isinstance(row['text'],str):counts['with_body_string']+=1;counts['written']+=bool(row['text'].strip());counts['explicit_empty_body']+=not bool(row['text'].strip())
        else:problem.append('TEXT_INVALID')
        if type(row.get('rating')) in (int,float) and row['rating'] in (1,2,3,4,5):counts['valid_rating']+=1
        else:problem.append('RATING_INVALID')
        for field in ('verified_purchase','incentivized'):
            if row.get(field) is not None and type(row[field]) is not bool:problem.append('PURCHASE_OR_INCENTIVE_FLAG_INVALID')
        if row.get('sku') is not None:
            counts['explicit_review_sku']+=1
            if row['sku']!=sku:problem.append('REVIEW_OWN_SKU_MISMATCH')
        raw=row.get('raw')
        if not isinstance(raw,dict):problem.append('RAW_OBJECT_MISSING')
        else:
            pairs=[('id','id'),('title','title'),('text','text'),('rating','rating'),('submitted','submissionTime')]
            if any(a not in row or b not in raw or row[a]!=raw[b] for a,b in pairs):problem.append('NORMALIZED_RAW_FIELDS_DISAGREE')
            else:counts['raw_fields_match']+=1
            if raw.get('badges'):counts['badges_present']+=1
            # This separate ID is reported only as coverage, never selected as canonical.
            link=raw.get('writeCommentUrl')
            if isinstance(link,str):
                try:
                    parsed=urlsplit(link)
                    match=re.fullmatch(r'/site/reviews/submission/([1-9][0-9]*)/review/([1-9][0-9]*)',parsed.path)
                    if match and not parsed.scheme and not parsed.netloc and match[1]==sku:
                        counts['with_comment_url_review_id']+=1;comment_ids.append(match[2])
                    elif match and not parsed.scheme and not parsed.netloc and match[1]!=sku:
                        problem.append('RAW_PRODUCT_ATTRIBUTION_MISMATCH')
                    else:problem.append('COMMENT_URL_CONTEXT_INVALID')
                except ValueError:problem.append('COMMENT_URL_CONTEXT_INVALID')
        if problem:issues.append({'row_number':index,'issues':problem})
        else:counts['valid_schema_rows']+=1
    duplicates=len(ids)-len(set(ids))
    if duplicates:errors.append('DUPLICATE_REVIEW_IDS')
    report['counts']={**dict(counts),'unique_reported_review_ids':len(set(ids)),'duplicate_review_ids':duplicates,
                      'unique_comment_url_review_ids':len(set(comment_ids))}
    report['row_issues']=issues
    warnings.extend(['SYNDICATION_UNVERIFIED','UUID_COMMENT_ID_CROSSWALK_UNVERIFIED','BADGES_NOT_INFERRED_AS_NORMALIZED_FLAGS','COMMERCIAL_RIGHTS_NOT_VERIFIED'])
    if counts['body_null'] or counts['body_missing']:warnings.append('MISSING_TEXT_NOT_CLASSIFIED_AS_RATING_ONLY')
    report['schema_usable_for_evaluation']=not errors and not issues and bool(rows)
    return report
