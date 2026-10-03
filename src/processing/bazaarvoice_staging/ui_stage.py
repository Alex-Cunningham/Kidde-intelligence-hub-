"""Separate, immutable Bazaarvoice visible-UI evidence staging; never merges CSVs."""
from __future__ import annotations
import hashlib
import json
import re
import shutil
from collections import Counter
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path
from urllib.parse import urlsplit, parse_qs
from .stage import sha256, write_json, write_jsonl, verify as verify_csv

FILTER_LABEL = 'Reviews are filtered by submission date.'


def parse_page(path: Path, *, source_kind='bazaarvoice_native_ui') -> tuple[dict, list[dict]]:
    if source_kind not in ('bazaarvoice_native_ui','bazaarvoice_native_ui_pre2024_archive'):raise ValueError('unsupported requested UI source kind')
    page = json.loads(path.read_text())
    if page.get('source_kind') != source_kind or page.get('schema_version') != 1:
        raise ValueError('unsupported UI page contract')
    url = urlsplit(page['source_url'])
    if url.scheme != 'https' or url.netloc != 'portal.bazaarvoice.com' or not re.fullmatch(r'/ratingsandreviews/reviews(?:/[1-9]\d*)?',url.path):
        raise ValueError('unexpected source UI')
    if page['filter_basis_visible'] != FILTER_LABEL:
        raise ValueError('missing visible submission filter evidence')
    start = date.fromisoformat(page['requested_start']);end = date.fromisoformat(page['requested_end'])
    if start > end: raise ValueError('invalid requested range')
    observed = datetime.fromisoformat(page['observed_at_utc'].replace('Z', '+00:00'))
    if observed.tzinfo is None or observed.utcoffset() != timezone.utc.utcoffset(observed):
        raise ValueError('capture timestamp must be UTC-aware')
    match = re.fullmatch(r'(\d[\d,]*)\s*[-–]\s*(\d[\d,]*) of (\d[\d,]*) Reviews', page['pagination'])
    if not match: raise ValueError('unrecognized visible pagination')
    first,last,total = (int(x.replace(',','')) for x in match.groups())
    if first < 1 or (first-1) % 25 or last != min(first+24,total) or total < last:
        raise ValueError('invalid visible pagination bounds')
    page_route=re.fullmatch(r'/ratingsandreviews/reviews/(\d+)',url.path)
    if page_route and int(page_route.group(1))!=(first-1)//25+1:
        raise ValueError('source route and visible page disagree')
    cards=page['cards'];snapshot=page['snapshot']
    if not isinstance(snapshot,str) or not snapshot or re.search(r'button "Show more"',snapshot):
        raise ValueError('missing snapshot or unexpanded review text')
    if len(cards) != last-first+1: raise ValueError('card count differs from visible pagination')
    records=[]
    for ordinal,card in enumerate(cards,start=1):
        visible=card['visible_text']
        ids=re.findall(r'^Review ID:\s*(\d+)\s*$',visible,re.M)
        labels=re.findall(r'^Posted by[^\n]* on ([A-Za-z]+ \d{1,2}, \d{4})\s*$',visible,re.M)
        if len(ids)!=1 or len(labels)!=1:raise ValueError('missing or ambiguous visible ID/date')
        review_id=ids[0]
        if review_id not in snapshot:raise ValueError('review ID absent from snapshot')
        displayed=datetime.strptime(labels[0],'%B %d, %Y').date().isoformat()
        ratings=card['rating_labels']
        if len(ratings)!=1 or not re.fullmatch('[1-5] / 5',ratings[0]):raise ValueError('invalid discrete UI rating')
        links=[]
        for link in card['links']:
            parsed=urlsplit(link['href']);target=re.fullmatch(r'/ratingsandreviews/review/(\d+)',parsed.path)
            query=parse_qs(parsed.query)
            if not target or target.group(1)!=review_id or query.get('isNative')!=['true'] or query.get('client')!=['Kidde']:
                raise ValueError('review link identity/native scope mismatch')
            if parsed.scheme not in ('','https') or (parsed.scheme and parsed.netloc!='portal.bazaarvoice.com') or (parsed.netloc and parsed.netloc!='portal.bazaarvoice.com'):raise ValueError('external or unsupported review detail link')
            links.append(link['href'])
        if not links:raise ValueError('missing review detail lineage')
        body=card.get('review_text')
        if body is not None and (not isinstance(body,str) or ' '.join(body.split()) not in ' '.join(visible.split())):
            raise ValueError('full visible review text not captured in card')
        if (card.get('title') is not None and not isinstance(card['title'],str)) or not isinstance(card['product_buttons'],list):
            raise ValueError('invalid title/product labels')
        record={'source_kind':source_kind,'destination_instance':'kidde_native',
                'review_id':review_id,'rating':int(ratings[0][0]),'title':card.get('title'),'review_text':body,
                'review_text_status':'visible_text_captured' if body and body.strip() else 'no_visible_review_text',
                'ui_posted_label_date_raw':labels[0],'ui_displayed_posted_date':displayed,
                'review_submitted_at':None,'review_published_at':None,'review_first_moderated_at':None,
                'review_collected_at':page['observed_at_utc'],'source_date_timezone':None,
                'source_product_id':None,'product_display_labels':card['product_buttons'],
                'product_mapping_status':'unknown_product_id_no_name_join',
                'analytical_date_status':'QUARANTINED_UI_POSTED_NOT_PROVEN_SUBMISSION',
                'advertised_filter_basis':FILTER_LABEL,'review_detail_url':links[-1],
                'source_page_sha256':sha256(path),'page_number':(first-1)//25+1,'card_ordinal':ordinal}
        record['record_sha256']=hashlib.sha256(json.dumps(record,sort_keys=True,separators=(',',':')).encode()).hexdigest()
        records.append(record)
    if re.findall(r'Review ID:\s*(\d+)',snapshot)!=[r['review_id'] for r in records]:
        raise ValueError('snapshot Review ID order/count differs from captured cards')
    metadata={'page_number':(first-1)//25+1,'first':first,'last':last,'declared_ui_total':total,
              'observed_at_utc':page['observed_at_utc'],'requested_start':page['requested_start'],
              'requested_end':page['requested_end'],'sha256':sha256(path),'filename':path.name}
    return metadata,records


def overlap_with_csv(records, csv_runs):
    reference={}
    for run in csv_runs:
        if not verify_csv(run):raise ValueError('unverified CSV overlap reference')
        for filename in ('staged.jsonl','quarantine.jsonl'):
            for line in (run/filename).read_text().splitlines():
                row=json.loads(line)
                if row['source_kind']=='native':reference.setdefault(row['review_id'],[]).append(row)
    counts=Counter();exceptions=[]
    for row in records:
        matches=reference.get(row['review_id'],[])
        if not matches:continue
        counts['overlap_distinct_ids']+=1
        if any(set(r['quarantine_reasons'])-{'duplicate_observation'} for r in matches):
            counts['quarantined_csv_identity']+=1;continue
        tuples={(r['rating_raw'],r['review_submission_date']) for r in matches}
        if len(tuples)!=1:
            counts['ambiguous_csv_identity']+=1;continue
        rating,submitted=next(iter(tuples))
        same_rating=Decimal(rating)==row['rating'];same_date=submitted==row['ui_displayed_posted_date']
        counts['rating_matches' if same_rating else 'rating_mismatches']+=1
        counts['displayed_vs_submission_date_matches' if same_date else 'displayed_vs_submission_date_mismatches']+=1
        if not same_date:
            exceptions.append({'ui_posted_date':row['ui_displayed_posted_date'],'csv_submission_raw':matches[0]['review_submission_raw'],
                               'csv_first_moderated_raw':matches[0]['review_first_moderated_raw']})
    return {'counts':dict(sorted(counts.items())),'date_mismatch_values_without_ids':exceptions,
            'corpora_merged':False,'date_equivalence_approved':False,
            'csv_reference_manifests':[{'run_id':p.name,'sha256':sha256(p/'manifest.json')} for p in csv_runs]}


def filter_metadata(path: Path, requested_start: str, requested_end: str):
    value=json.loads(path.read_text());snapshot=value.get('snapshot',value.get('panel_snapshot'));url=urlsplit(value['source_url'])
    if not isinstance(snapshot,str) or ('snapshot' in value and 'panel_snapshot' in value and value['snapshot']!=value['panel_snapshot']):raise ValueError('missing or conflicting filter snapshot')
    if value.get('schema_version')!=1 or url.scheme!='https' or url.netloc!='portal.bazaarvoice.com' or not re.fullmatch(r'/ratingsandreviews/reviews(?:/[1-9]\d*)?',url.path):
        raise ValueError('invalid auxiliary filter source')
    parts=re.findall(r'spinbutton "(month|day|year)": "(\d+)"',snapshot)
    if [part[0] for part in parts]!=['month','day','year','month','day','year'] or FILTER_LABEL not in snapshot:
        raise ValueError('missing explicit date-panel evidence')
    numbers=[int(part[1]) for part in parts]
    start=date(numbers[2],numbers[0],numbers[1]).isoformat();end=date(numbers[5],numbers[3],numbers[4]).isoformat()
    if (start,end)!=(requested_start,requested_end):raise ValueError('filter panel and captured scope disagree')
    observed=datetime.fromisoformat(value['observed_at_utc'].replace('Z','+00:00'))
    if observed.tzinfo is None or observed.utcoffset()!=timezone.utc.utcoffset(observed):raise ValueError('filter observation must be UTC-aware')
    return {'stored_path':'auxiliary/filter-evidence.json','sha256':sha256(path),'observed_at_utc':value['observed_at_utc'],
            'requested_start':start,'requested_end':end,'advertised_filter_basis':FILTER_LABEL,
            'ui_posted_submission_equivalence_approved':False}


def stage_ui(page_paths, *, output_root: Path, run_id: str, csv_runs=(), filter_evidence: Path | None = None, source_kind='bazaarvoice_native_ui'):
    if not re.fullmatch(r'[A-Za-z0-9_.-]+',run_id) or run_id in ('.','..'):raise ValueError('unsafe run ID')
    if not page_paths or len({p.resolve() for p in page_paths})!=len(page_paths):raise ValueError('empty or repeated page paths')
    parsed=sorted(((parse_page(p,source_kind=source_kind),p) for p in page_paths),key=lambda x:x[0][0]['page_number'])
    pages=[x[0][0] for x in parsed];records=[r for x in parsed for r in x[0][1]]
    if [p['page_number'] for p in pages]!=list(range(1,len(pages)+1)):raise ValueError('missing or repeated consecutive UI page')
    scopes={(p['requested_start'],p['requested_end'],p['declared_ui_total']) for p in pages}
    if len(scopes)!=1:raise ValueError('UI scope or total changed across pages')
    if len({r['review_id'] for r in records})!=len(records):raise ValueError('duplicate Review ID across pages; reacquire consistent pages')
    auxiliary=filter_metadata(filter_evidence,pages[0]['requested_start'],pages[0]['requested_end']) if filter_evidence else None
    run=output_root/run_id
    run.mkdir(parents=True,exist_ok=False)
    try:
        (run/'raw').mkdir()
        for ((metadata,_),original) in parsed:
            copy=run/'raw'/metadata['filename'];shutil.copyfile(original,copy)
            if sha256(copy)!=metadata['sha256']:raise ValueError('page changed during copy')
            copy.chmod(0o444)
        if auxiliary:
            (run/'auxiliary').mkdir()
            shutil.copyfile(filter_evidence,run/auxiliary['stored_path'])
            if sha256(run/auxiliary['stored_path'])!=auxiliary['sha256']:raise ValueError('filter evidence changed during copy')
            (run/auxiliary['stored_path']).chmod(0o444)
        overlap=overlap_with_csv(records,csv_runs)
        write_jsonl(run/'staged_ui.jsonl',records)
        ratings=Counter(r['rating'] for r in records);total=pages[0]['declared_ui_total']
        summary={'source_kind':source_kind,'captured_distinct_ids':len(records),'declared_ui_total':total,
                 'captured_pages':len(pages),'expected_pages':(total+24)//25,
                 'declared_ui_population_fully_captured':pages[-1]['last']==total,
                 'client_or_historical_completeness_proven':False,'analytical_submission_date_quarantined':len(records),
                 'unmapped_product_id_rows':len(records),'text_absent_rows':sum(not (r['review_text'] or '').strip() for r in records),
                 'rating_buckets':{str(i):ratings[i] for i in range(1,6)},
                 'average_observed_rating':str(Decimal(sum(r['rating'] for r in records))/len(records)),
                 'capture_observed_at_utc_min':min(datetime.fromisoformat(p['observed_at_utc'].replace('Z','+00:00')) for p in pages).isoformat(),
                 'capture_observed_at_utc_max':max(datetime.fromisoformat(p['observed_at_utc'].replace('Z','+00:00')) for p in pages).isoformat(),
                 'ui_posted_date_min':min(r['ui_displayed_posted_date'] for r in records),
                 'ui_posted_date_max':max(r['ui_displayed_posted_date'] for r in records),
                 'requested_start':pages[0]['requested_start'],'requested_end':pages[0]['requested_end'],
                 'displayed_posted_dates_before_requested_start':sum(r['ui_displayed_posted_date']<pages[0]['requested_start'] for r in records),
                 'displayed_posted_dates_after_requested_end':sum(r['ui_displayed_posted_date']>pages[0]['requested_end'] for r in records),
                 'scope':'visible native UI observations under advertised submission filter; not merged with CSV',
                 'overlap':overlap,'filter_configuration_evidence':auxiliary,'production_write_executed':False}
        write_json(run/'summary.json',summary)
        manifest={'schema_version':1,'run_id':run_id,'pages':pages,'auxiliary_evidence':[auxiliary] if auxiliary else [],'outputs_sha256':{name:sha256(run/name) for name in ('staged_ui.jsonl','summary.json')}}
        write_json(run/'manifest.json',manifest);(run/'manifest.sha256').write_text(sha256(run/'manifest.json')+'\n')
        if not verify_ui(run):raise ValueError('UI stage verification failed')
        return summary
    except BaseException:
        shutil.rmtree(run);raise


def verify_ui(run):
    manifest=json.loads((run/'manifest.json').read_text())
    return (sha256(run/'manifest.json')==(run/'manifest.sha256').read_text().strip()
            and all(sha256(run/'raw'/p['filename'])==p['sha256'] for p in manifest['pages'])
            and all(sha256(run/item['stored_path'])==item['sha256'] for item in manifest.get('auxiliary_evidence',[]))
            and all(sha256(run/name)==digest for name,digest in manifest['outputs_sha256'].items()))


def serve_ui(run, *, date_basis=None, start=None, end_exclusive=None, review_id=None):
    """Local-only UI corpus query. Filtering requires explicit displayed-date basis."""
    if not verify_ui(run):raise ValueError('UI evidence seal changed')
    if (start or end_exclusive) and date_basis!='ui_displayed_posted_date':
        raise ValueError('UI submission/publication date is unproven; explicit UI displayed-date basis required')
    if date_basis not in (None,'ui_displayed_posted_date'):raise ValueError('unsupported date basis')
    if start and end_exclusive and start>=end_exclusive:raise ValueError('invalid displayed-date period')
    selected=[]
    for line in (run/'staged_ui.jsonl').read_text().splitlines():
        row=json.loads(line);day=date.fromisoformat(row['ui_displayed_posted_date'])
        if start and day<start:continue
        if end_exclusive and day>=end_exclusive:continue
        if review_id and row['review_id']!=review_id:continue
        selected.append(row)
    return {'rows':selected,'local_sensitive_do_not_commit':True,'date_basis':date_basis,
            'observed_volume':len(selected) if selected else None,'source_product_mapped':False,'corpora_merged':False}
