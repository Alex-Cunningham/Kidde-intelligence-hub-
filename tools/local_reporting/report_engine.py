"""Read-only, release-bound Kidde reports. No network, SQL writer or Power BI dependency."""
import argparse, csv, hashlib, html, json, math, re, sqlite3, sys
from collections import defaultdict
from datetime import date, datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

APPROVED = ('Amazon','Best Buy','Home Depot US','Kidde.com',"Lowe's",'Target','Walmart')
BRANDS = ('Kidde','First Alert','BRK','X-Sense','USI')
FIELDS = {'start','end','brands','retailers','product_classes','models','listings','themes','written_only','group_by','title'}
THEMES = {'Chirping':'Chirping','False alarms':'Falsealarms','Support':'Support','Ease of use':'Easeofuse','Setup':'Setup'}
GROUPS = {'brand':'Brand','retailer':'Retailer','month':'Month','product':'SourceListing','category':'ProductClass'}
SOURCE_HASH = 'baedb952479a36e52b5517e90193509fc3cd1bacad6b377776bc96ac2c3e6186'

def sha(path): return hashlib.sha256(Path(path).read_bytes()).hexdigest()
def written(r): return bool((r.get('ReviewText') or '').replace('\u00a0',' ').strip())
def display(v, percent=False):
    if v is None: return 'Unavailable'
    if percent: return f'{Decimal(str(v*100)).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)}%'
    return str(Decimal(str(v)).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP))

def metrics(rows):
    stars=[r['Rating'] for r in rows]
    n=len(stars)
    return {'total_ratings':n,'total_reviews':sum(written(r) for r in rows),
            'rating_score':sum(stars)/n if n else None,
            'top_two_box':sum(s>=4 for s in stars)/n if n else None,
            'bottom_two_box':sum(s<=2 for s in stars)/n if n else None}

def validate_rows(rows):
    seen=set()
    for r in rows:
        for f in ('ObservationKey','Brand','Retailer','SourceListing','SourceDate'):
            if not isinstance(r.get(f),str) or not r[f].strip(): raise ValueError(f'Missing required {f}')
        if r['ObservationKey'] in seen: raise ValueError('Duplicate identity')
        seen.add(r['ObservationKey'])
        
        if not re.fullmatch(r'\d{4}-\d{2}-\d{2}',r['SourceDate']): raise ValueError('Noncanonical date')
        date.fromisoformat(r['SourceDate'])
        if type(r.get('Rating')) is not int or not 1<=r['Rating']<=5: raise ValueError('Invalid rating')
        if r['Brand'] not in BRANDS: raise ValueError('Unrecognized brand')
    return seen

def build_snapshot(source, destination, expected_hash, release_id):
    if sha(source)!=expected_hash: raise ValueError('Source SHA-256 mismatch')
    rows=json.loads(Path(source).read_text());validate_rows(rows)
    p=Path(destination)
    # Existing snapshots are never overwritten, including partially built files.
    p.parent.mkdir(parents=True,exist_ok=True)
    with p.open('xb'): pass
    con=sqlite3.connect(p)
    try:
        con.execute('CREATE TABLE observations(identity TEXT PRIMARY KEY, payload TEXT NOT NULL)')
        con.execute('CREATE TABLE metadata(key TEXT PRIMARY KEY,value TEXT NOT NULL)')
        con.executemany('INSERT INTO observations VALUES(?,?)',[(r['ObservationKey'],json.dumps(r,ensure_ascii=False)) for r in rows])
        meta={'release_id':release_id,'source_sha256':expected_hash,'total_observations':len(rows),
              'dated_2026':sum(r['SourceDate'].startswith('2026-') for r in rows),
              'coverage':'Partial source coverage; no verified market denominator',
              'created_utc':datetime.now(timezone.utc).isoformat()}
        con.executemany('INSERT INTO metadata VALUES(?,?)',[(k,json.dumps(v)) for k,v in meta.items()]);con.commit()
    finally: con.close()
    seal={'database_sha256':sha(p),'release_id':release_id,'source_sha256':expected_hash,'row_count':len(rows)}
    p.with_suffix('.manifest.json').write_text(json.dumps(seal,indent=2))
    p.chmod(0o444)
    return seal

def load_snapshot(path):
    p=Path(path).resolve();seal=json.loads(p.with_suffix('.manifest.json').read_text())
    if sha(p)!=seal['database_sha256']: raise ValueError('Snapshot seal mismatch')
    con=sqlite3.connect(p.as_uri()+'?mode=ro',uri=True)
    try:
        con.execute('PRAGMA query_only=ON')
        if con.execute('PRAGMA integrity_check').fetchone()[0]!='ok': raise ValueError('SQLite integrity failure')
        meta={k:json.loads(v) for k,v in con.execute('SELECT key,value FROM metadata')}
        rows=[json.loads(x[0]) for x in con.execute('SELECT payload FROM observations ORDER BY identity')]
    finally: con.close()
    validate_rows(rows)
    if len(rows)!=seal['row_count'] or meta['source_sha256']!=seal['source_sha256'] or meta['release_id']!=seal['release_id']:
        raise ValueError('Snapshot metadata mismatch')
    return rows,meta,seal

def validate_request(req):
    if not isinstance(req,dict) or set(req)-FIELDS: raise ValueError('Unknown report condition; no arbitrary SQL or score overrides')
    for f in ('start','end'):
        if f not in req: raise ValueError('Explicit start and end dates required')
        if not isinstance(req[f],str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}',req[f]): raise ValueError('Use YYYY-MM-DD dates')
        date.fromisoformat(req[f])
    if req['start']>req['end']: raise ValueError('Start exceeds end')
    q=dict(req)
    q.setdefault('brands',['Kidde']);q.setdefault('retailers',list(APPROVED));q.setdefault('group_by',['brand','retailer'])
    for f in ('brands','retailers','product_classes','models','listings','themes','group_by'):
        if f in q and (not isinstance(q[f],list) or not q[f] or any(not isinstance(v,str) for v in q[f]) or len(set(q[f]))!=len(q[f])):
            raise ValueError(f'{f} must be a nonempty unique string list')
    if set(q['brands'])-set(BRANDS): raise ValueError('Unsupported brand')
    if len(q['brands'])>2 or (len(q['brands'])==2 and 'Kidde' not in q['brands']): raise ValueError('Compare Kidde against one competitor only')
    if set(q['retailers'])-set(APPROVED): raise ValueError('Retailer outside approved scope')
    if len(q['group_by'])>2: raise ValueError('Choose at most two grouping dimensions')
    if set(q['group_by'])-set(GROUPS): raise ValueError('Unsupported grouping')
    if 'product' in q['group_by'] and 'retailer' not in q['group_by']: raise ValueError('Product grouping must include retailer to preserve source namespace')
    if set(q.get('themes',[]))-set(THEMES): raise ValueError('Unsupported theme')
    if 'written_only' in q and type(q['written_only']) is not bool: raise ValueError('written_only must be boolean')
    if 'title' in q and (not isinstance(q['title'],str) or not 1<=len(q['title'])<=160): raise ValueError('Invalid title')
    return q

def run_report(rows, meta, seal, req):
    q=validate_request(req)
    for f,col in [('product_classes','ProductClass'),('models','Model'),('listings','SourceListing')]:
        if set(q.get(f,[]))-{r.get(col) for r in rows}: raise ValueError(f'Unverified or unavailable {f}')
    for listing in q.get('listings',[]):
        namespaces={(r['Brand'],r['Retailer']) for r in rows if r['SourceListing']==listing and r['Brand'] in q['brands'] and r['Retailer'] in q['retailers']}
        if len(namespaces)>1: raise ValueError('Listing ID is ambiguous across selected source namespaces; narrow brand and retailer')
    rr=[]
    for r in rows:
        if not q['start']<=r['SourceDate']<=q['end'] or r['Brand'] not in q['brands'] or r['Retailer'] not in q['retailers']: continue
        if any(q.get(f) and r.get(col) not in q[f] for f,col in [('product_classes','ProductClass'),('models','Model'),('listings','SourceListing')]): continue
        if q.get('written_only') and not written(r): continue
        if q.get('themes') and not any(r.get(THEMES[t])==1 for t in q['themes']): continue
        rr.append(r)
    buckets=defaultdict(list)
    for r in rr: buckets[tuple(r.get(GROUPS[g]) or 'Unavailable' for g in q['group_by'])].append(r)
    grouped=[dict(zip(q['group_by'],key),**metrics(value)) for key,value in sorted(buckets.items())]
    # Include selected brand-retailer empty cells instead of implying missing data is zero stars.
    if q['group_by']==['brand','retailer']:
        existing={(g['brand'],g['retailer']) for g in grouped}
        for b in q['brands']:
            for retailer in q['retailers']:
                if (b,retailer) not in existing: grouped.append({'brand':b,'retailer':retailer,**metrics([])})
        grouped.sort(key=lambda g:(g['brand'],g['retailer']))
    out={'title':q.get('title','Kidde review intelligence report'),'filters':q,'release':meta,
         'snapshot_sha256':seal['database_sha256'],'generated_utc':datetime.now(timezone.utc).isoformat(),
         'basis':'Eligible source-dated destination observations; captured population only',
         'overall':metrics(rr),'groups':grouped,
         'monthly':[{'month':m,**metrics([r for r in rr if r['SourceDate'][:7]==m])} for m in sorted({r['SourceDate'][:7] for r in rr})],
         'identity_sha256':hashlib.sha256('\n'.join(sorted(r['ObservationKey'] for r in rr)).encode()).hexdigest(),
         'limits':['Not a retailer headline rating or unique-person census.','Syndicated destination observations can share an original review.','Keyword themes are overlapping signals, not NPS, causation or validated sentiment.']}
    return out,rr

def export_report(result, rows, output):
    from reportlab.lib import colors
    from reportlab.lib.styles import getSampleStyleSheet,ParagraphStyle
    from reportlab.lib.enums import TA_LEFT
    from reportlab.lib.pagesizes import A4,landscape
    from reportlab.platypus import SimpleDocTemplate,Paragraph,Spacer,Table,TableStyle,PageBreak
    p=Path(output);p.mkdir(parents=True,exist_ok=False)
    (p/'report.json').write_text(json.dumps(result,indent=2,ensure_ascii=False))
    keys=result['filters']['group_by']+['total_ratings','total_reviews','rating_score','top_two_box','bottom_two_box']
    with (p/'metrics.csv').open('w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=keys);w.writeheader();w.writerows({k:spreadsheet_safe(v) for k,v in row.items()} for row in result['groups'])
    # Evidence index contains IDs and provenance, not review bodies or customer names.
    fields=['ObservationKey','Brand','Retailer','SourceListing','SourceDate','DateBasis','Rating','EvidenceSHA256','SourceURL']
    with (p/'evidence-index.csv').open('w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=fields,extrasaction='ignore');w.writeheader();w.writerows({k:spreadsheet_safe(r.get(k)) for k in fields} for r in rows)
    styles=getSampleStyleSheet();styles.add(ParagraphStyle(name='SmallNote',fontSize=8,leading=11,textColor=colors.HexColor('#555555')))
    story=[Paragraph(html.escape(result['title']),styles['Title']),Paragraph(f"{result['filters']['start']} to {result['filters']['end']} | Rating score out of five",styles['Normal']),Spacer(1,12)]
    m=result['overall']
    story.append(Paragraph('Combined selected population' if len(result['filters']['brands'])>1 else result['filters']['brands'][0]+' selected population',styles['Heading2']))
    story.append(Paragraph(f"Total Ratings {m['total_ratings']:,} &nbsp; Total Reviews {m['total_reviews']:,} &nbsp; Rating Score {display(m['rating_score'])} &nbsp; 4–5 Stars {display(m['top_two_box'],True)} &nbsp; 1–2 Stars {display(m['bottom_two_box'],True)}",styles['Normal']))
    story.append(Spacer(1,12))
    data=[[g.replace('_',' ').title() for g in result['filters']['group_by']]+['Total Ratings','Total Reviews','Rating Score','4–5 Stars','1–2 Stars']]
    for r in result['groups']:
        data.append([str(r[g]) for g in result['filters']['group_by']]+[str(r['total_ratings']),str(r['total_reviews']),display(r['rating_score']),display(r['top_two_box'],True),display(r['bottom_two_box'],True)])
    wrapped=[[Paragraph(html.escape(c),styles['SmallNote']) for c in row] for row in data]
    widths=[110]*len(result['filters']['group_by'])+[72,72,72,64,64]
    t=Table(wrapped,colWidths=widths,repeatRows=1,hAlign='LEFT');t.setStyle(TableStyle([('BACKGROUND',(0,0),(-1,0),colors.HexColor('#eeeeee')),('GRID',(0,0),(-1,-1),.3,colors.HexColor('#cccccc')),('VALIGN',(0,0),(-1,-1),'TOP'),('LEFTPADDING',(0,0),(-1,-1),6),('RIGHTPADDING',(0,0),(-1,-1),6),('TOPPADDING',(0,0),(-1,-1),6),('BOTTOMPADDING',(0,0),(-1,-1),6)]));story.append(t)
    story.append(Spacer(1,16))
    story.append(Paragraph('Selected conditions',styles['Heading2']))
    for k,v in result['filters'].items():
        if k!='title': story.append(Paragraph(html.escape(k.replace('_',' ').title()+': '+(', '.join(v) if isinstance(v,list) else str(v))),styles['SmallNote']))
    story.extend([Spacer(1,10),Paragraph(html.escape(result['release']['coverage']),styles['SmallNote']),Paragraph(html.escape('Release: '+result['release']['release_id']+' | '+result['basis']),styles['SmallNote'])])
    def footer(c,d):
        c.saveState();c.setFont('Helvetica',8);c.drawString(36,22,'Kidde Intelligence Hub | '+result['release']['release_id']);c.drawRightString(805,22,str(d.page));c.restoreState()
    SimpleDocTemplate(str(p/'report.pdf'),pagesize=landscape(A4),leftMargin=36,rightMargin=36,topMargin=36,bottomMargin=40).build(story,onFirstPage=footer,onLaterPages=footer)
    manifest={'created_utc':result['generated_utc'],'release':result['release']['release_id'],'snapshot_sha256':result['snapshot_sha256'],'files':{x.name:sha(x) for x in p.iterdir() if x.is_file()}}
    (p/'manifest.json').write_text(json.dumps(manifest,indent=2));return manifest

def spreadsheet_safe(v):
    return "'"+v if isinstance(v,str) and v.lstrip().startswith(('=','+','-','@')) else v

def main():
    ap=argparse.ArgumentParser();sub=ap.add_subparsers(dest='action',required=True)
    build=sub.add_parser('seal');build.add_argument('--source',required=True);build.add_argument('--snapshot',required=True);build.add_argument('--sha256',required=True);build.add_argument('--release',required=True)
    run=sub.add_parser('report');run.add_argument('--snapshot',required=True);run.add_argument('--request',required=True);run.add_argument('--output',required=True)
    args=ap.parse_args()
    if args.action=='seal': print(json.dumps(build_snapshot(args.source,args.snapshot,args.sha256,args.release),indent=2))
    else:
        rows,meta,seal=load_snapshot(args.snapshot);result,selected=run_report(rows,meta,seal,json.loads(Path(args.request).read_text()));export_report(result,selected,args.output);print(json.dumps({'overall':result['overall'],'output':str(Path(args.output).resolve())},indent=2))
if __name__=='__main__': main()
