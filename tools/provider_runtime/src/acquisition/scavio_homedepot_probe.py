"""Audit observed Home Depot default photo-review responses, never ingestion."""
from .scavio_probe import audit_payload as _costco_audit, _number
from urllib.parse import urlsplit


def audit_payload(payload, *, item_id, page=1, http_status=200):
    if not _number(item_id):raise ValueError('INVALID_ITEM_ID')
    if type(page) is not int or not 1<=page<=500:raise ValueError('INVALID_PAGE')
    data=payload.get('data') if isinstance(payload,dict) else None
    data=data if isinstance(data,dict) else {}
    rows=data.get('reviews')
    mapped=[]
    if isinstance(rows,list):
        for row in rows:
            if isinstance(row,dict):mapped.append({**row,'review_id':row.get('id')})
            else:mapped.append(row)
    normalized={**(payload if isinstance(payload,dict) else {}),'data':{
        **data,'product_id':data.get('item_id'),'limit':data.get('page_size'),'reviews':mapped}}
    report=_costco_audit(normalized,product_id=item_id,page=page,sort_by='newest',limit=30,http_status=http_status)
    report.update(provider='Scavio Home Depot',expected={'item_id':item_id,'page':page},
                  ordering='Provider default photoreview; no chronological completeness claim.',
                  docs=['https://scavio.dev/docs/homedepot-reviews'],
                  identity_semantics='Provider-reported Home Depot review IDs; independent retailer and syndication crosswalk unverified.')
    report['warnings']=[x for x in report['warnings'] if x!='SORT_NOT_ECHOED_BY_PROVIDER']
    report['warnings'].append('PHOTO_REVIEW_ORDER_NOT_CHRONOLOGICAL')
    if data.get('sort')!='photoreview':report['errors'].append('UNEXPECTED_PROVIDER_DEFAULT_SORT')
    if not isinstance(rows,list):report['errors'].append('REVIEWS_ARRAY_MISSING')
    try:
        url=urlsplit(data.get('url',''))
        valid=(url.scheme=='https' and url.hostname in ('www.homedepot.com','homedepot.com') and url.port in (None,443)
               and not url.username and not url.password and not url.query and not url.fragment and url.path.startswith('/p/')
               and url.path.rstrip('/').endswith('/'+item_id))
    except (ValueError,TypeError):valid=False
    if not valid:report['errors'].append('PRODUCT_URL_MISMATCH')
    for i,row in enumerate(rows if isinstance(rows,list) else [],1):
        if isinstance(row,dict) and (type(row.get('rating_max')) not in (int,float) or row.get('rating_max')!=5):
            report['row_issues'].append({'row_number':i,'issues':['RATING_SCALE_NOT_FIVE']})
    report['schema_usable_for_evaluation']=report['schema_usable_for_evaluation'] and not report['errors'] and not report['row_issues']
    return report
