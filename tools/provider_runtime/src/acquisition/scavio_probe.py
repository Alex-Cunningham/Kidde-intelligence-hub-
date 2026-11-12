"""Offline audit of the observed Costco Scavio response; never ingests rows."""
from collections import Counter
from datetime import datetime, timezone
import re

SORTS={'newest','oldest','highest_rating','lowest_rating','most_helpful'}
def _number(value):
    return isinstance(value,str) and bool(re.fullmatch(r'[1-9][0-9]*',value))

def audit_payload(payload, *, product_id, page=1, sort_by='newest', limit=25, http_status=200):
    if not _number(product_id):raise ValueError('INVALID_PRODUCT_ID')
    if type(page) is not int or not 1<=page<=500:raise ValueError('INVALID_PAGE')
    if type(limit) is not int or not 1<=limit<=100:raise ValueError('INVALID_LIMIT')
    if sort_by not in SORTS:raise ValueError('INVALID_SORT')
    errors=[];warnings=[];issues=[]
    report={'provider':'Scavio','state':'NOT_SOURCE_QUALIFIED','evaluation_only':True,'network_requests':0,
            'ingested_observations':0,'promoted_observations':0,'production_evidence_eligible':False,
            'commercial_use_rights_verified':False,'source_automation_permission_verified':False,
            'literal_text_fidelity_verified':False,'own_reviewed_product_identity_verified':False,
            'expected':{'product_id':product_id,'page':page,'sort_by':sort_by,'limit':limit},
            'http_status':http_status,'demo':None,'errors':errors,'warnings':warnings,'row_issues':issues,
            'identity_semantics':'Provider-reported Costco review IDs; independent retailer identity unverified.',
            'date_semantics':'submitted_at offset retained verbatim in raw evidence; no timestamp conversion.',
            'coverage':'One page only; no completeness claim.',
            'docs':['https://scavio.dev/docs/costco-reviews'],
            'aggregate_totals_not_counted_as_observations':True}
    if http_status!=200:errors.append('HTTP_REQUEST_FAILED')
    if not isinstance(payload,dict):payload={};errors.append('MALFORMED_RESPONSE_OBJECT')
    if payload.get('success') is False or payload.get('error'):errors.append('PROVIDER_ERROR_OR_QUOTA_FAILURE')
    data=payload.get('data')
    if not isinstance(data,dict):data={};errors.append('RESPONSE_DATA_MISSING')
    for key,expected in [('product_id',product_id),('page',page),('limit',limit)]:
        if type(data.get(key)) is not type(expected) or data.get(key)!=expected:errors.append('RESPONSE_'+key.upper()+'_MISMATCH')
    for key in ('credits_used','credits_remaining'):
        value=payload.get(key)
        if type(value) not in (int,float) or not 0<=value<10**12:errors.append('INVALID_'+key.upper())
        else:report[key]=value
    reviews=data.get('reviews')
    if not isinstance(reviews,list):reviews=[];errors.append('REVIEWS_ARRAY_MISSING')
    if len(reviews)>limit:errors.append('RESPONSE_EXCEEDS_PAGE_LIMIT')
    if type(data.get('count')) is not int or data.get('count')!=len(reviews):errors.append('RESPONSE_COUNT_MISMATCH')
    totals=Counter(rows=len(reviews),with_review_id=0,with_valid_date=0,dated_2026=0,written=0,body_null=0,body_missing=0,valid_schema_rows=0,external_source=0)
    ids=[]
    for n,row in enumerate(reviews,1):
        issue=[]
        if not isinstance(row,dict):issues.append({'row_number':n,'issues':['ROW_NOT_OBJECT']});continue
        if _number(row.get('review_id')):ids.append(row['review_id']);totals['with_review_id']+=1
        else:issue.append('REVIEW_ID_MISSING_OR_INVALID')
        stamp=row.get('submitted_at')
        try:
            if not isinstance(stamp,str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?(?:Z|[+-]\d{2}:\d{2})',stamp):raise ValueError()
            dt=datetime.fromisoformat(stamp.replace('Z','+00:00'))
            if dt>datetime.now(timezone.utc):raise ValueError()
            totals['with_valid_date']+=1;totals['dated_2026']+=dt.year==2026
        except ValueError:issue.append('SOURCE_DATE_MISSING_INVALID_OR_FUTURE')
        if type(row.get('rating')) not in (int,float) or row.get('rating') not in (1,2,3,4,5):issue.append('RATING_INVALID')
        for field in ('title','text'):
            if field not in row:
                if field=='text':totals['body_missing']+=1;issue.append('BODY_FIELD_MISSING')
            elif row[field] is not None and not isinstance(row[field],str):issue.append(field.upper()+'_NOT_STRING_OR_NULL')
        if row.get('text') is None:totals['body_null']+=1
        elif isinstance(row['text'],str):totals['written']+=bool(row['text'].strip())
        if type(row.get('syndicated')) is not bool:issue.append('SOURCE_PROVENANCE_UNDECLARED')
        elif row['syndicated']:
            totals['external_source']+=1;warnings.append('SYNDICATION_SOURCE_UNKNOWN_NOT_VERIFIED')
        if issue:issues.append({'row_number':n,'issues':issue})
        else:totals['valid_schema_rows']+=1
    duplicates=sum(v-1 for v in Counter(ids).values())
    if duplicates:errors.append('DUPLICATE_REVIEW_IDS_IN_RESPONSE')
    report['counts']={**dict(totals),'unique_reported_review_ids':len(set(ids)),'duplicate_review_ids':duplicates}
    report['syndication_source_verified']=False
    if totals['body_missing'] or totals['body_null']:warnings.append('MISSING_BODY_IS_NOT_PROOF_OF_RATING_ONLY_OBSERVATION')
    warnings.extend(['SORT_NOT_ECHOED_BY_PROVIDER','RETAILER_LITERAL_FIDELITY_AND_OWN_PRODUCT_ATTRIBUTION_UNVERIFIED','COMMERCIAL_RIGHTS_NOT_VERIFIED'])
    report['schema_usable_for_evaluation']=not errors and not issues and bool(reviews)
    return report
