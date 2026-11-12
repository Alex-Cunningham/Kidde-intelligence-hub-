"""Audit extracted unchanged from retained Scavio recovery contract; no worker or SQL."""
from datetime import datetime, timezone
import math
def audit(payload,site,listing,page):
 d=payload.get('data') if isinstance(payload,dict) else None
 if not isinstance(d,dict) or payload.get('success') is False or payload.get('error'):raise ValueError('PROVIDER_RESPONSE_INVALID')
 field='item_id' if site=='lowes' else 'product_id'
 if str(d.get(field))!=listing:raise ValueError('LISTING_MISMATCH')
 if site=='lowes' and (d.get('page')!=page or d.get('sort')!='newest'):raise ValueError('PAGE_OR_SORT_MISMATCH')
 rows=d.get('reviews');count=d.get('count');page_size=25 if site=='costco' else 10
 if not isinstance(rows,list) or type(count) is not int or count!=len(rows) or count>page_size:raise ValueError('COUNT_INVALID')
 ids=[];years=[]
 for r in rows:
  rid=r.get('id' if site=='lowes' else 'review_id') if isinstance(r,dict) else None
  if not isinstance(rid,str) or not rid.strip():raise ValueError('REVIEW_ID_MISSING')
  if type(r.get('rating')) not in (int,float) or r['rating'] not in (1,2,3,4,5):raise ValueError('RATING_INVALID')
  if r.get('text') is not None and not isinstance(r['text'],str):raise ValueError('TEXT_INVALID')
  stamp=r.get('submitted_at')
  if not isinstance(stamp,str):raise ValueError('DATE_INVALID')
  try:dt=datetime.fromisoformat(stamp.replace('Z','+00:00'))
  except ValueError:
   try:dt=datetime.strptime(stamp,'%m/%d/%Y')
   except ValueError:raise ValueError('DATE_INVALID') from None
  if dt.date()>datetime.now(timezone.utc).date():raise ValueError('FUTURE_DATE')
  ids.append(rid);years.append(dt.year)
 if len(ids)!=len(set(ids)):raise ValueError('DUPLICATE_IDS')
 total=d.get('total_results' if site in ('lowes','costco') else 'total_review_count')
 if type(total) is not int or total<0 or total<count:raise ValueError('TOTAL_INVALID')
 end=not rows or len(rows)<page_size or page>=math.ceil(total/page_size)
 if site=='lowes':
  if type(d.get('total_pages')) is not int or d['total_pages']!=math.ceil(total/10):raise ValueError('PAGINATION_INVALID')
  if years and max(years)<2026:end=True
 if site=='costco':
  if d.get('limit')!=25 or d.get('total_pages')!=math.ceil(total/25):raise ValueError('PAGINATION_INVALID')
  if years and max(years)<2026:end=True
 return {'ids':ids,'raw_rows':len(rows),'written_2026':sum(y==2026 and bool(r.get('text','') and r['text'].strip()) for y,r in zip(years,rows)),'next_page':None if end else page+1}
