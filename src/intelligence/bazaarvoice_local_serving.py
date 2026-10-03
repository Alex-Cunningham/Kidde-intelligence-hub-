"""Local-only rating-first serving with verified raw evidence drillthrough."""
from __future__ import annotations
import hashlib
import json
import sqlite3
from collections import Counter, defaultdict
from datetime import date
from decimal import Decimal
from pathlib import Path
from src.processing.bazaarvoice_staging.stage import verify, sha256, csv_rows, _row_hash, observed_date

FILTERS = {'source_kind', 'destination_instance', 'source_product_id'}


def identity_key(row):
    grain = [row['source_kind'], row['destination_instance'], row['review_id']]
    return hashlib.sha256(json.dumps(grain, separators=(',', ':')).encode()).hexdigest()


def _raw_record(run, record):
    relative = Path(record['raw_evidence_path'])
    path = (run / relative).resolve()
    if relative.is_absolute() or not path.is_relative_to(run.resolve()):
        raise ValueError('raw evidence escaped run')
    if sha256(path) != record['raw_file_sha256']:
        raise ValueError('raw evidence hash mismatch')
    _, rows = csv_rows(path)
    ordinal = record['csv_line'] - 2
    if ordinal < 0 or ordinal >= len(rows):
        raise ValueError('invalid CSV record ordinal')
    raw = rows[ordinal]
    if _row_hash(raw) != record['record_sha256']:
        raise ValueError('raw record hash mismatch')
    # A valid seal alone does not establish the normalization's lineage.
    for field, raw_field in [('review_id', 'Review ID'), ('source_product_id', 'Product ID')]:
        if record[field] != raw.get(raw_field, '').strip():
            raise ValueError('normalized identity disagrees with raw')
    if record['review_submission_raw'] != raw.get('Review Submission Date', ''):
        raise ValueError('normalized submission disagrees with raw')
    expected_destination = raw.get('Network Destination (Destination Instance)', '').strip() if record['source_kind'] == 'network' else 'kidde_native'
    if record['destination_instance'] != expected_destination:
        raise ValueError('normalized destination disagrees with raw')
    if record['review_first_moderated_raw'] != raw.get('Review First Moderated Date', ''):
        raise ValueError('normalized moderation disagrees with raw')
    if record['rating_raw'] != raw.get('Overall Rating', ''):
        raise ValueError('normalized rating disagrees with raw')
    return raw


def build_database(run_dirs: list[Path], output: Path, *, acquisition_sidecars: list[Path] | None = None) -> dict:
    if output.exists():
        raise FileExistsError('immutable local database already exists')
    if len({p.resolve() for p in run_dirs}) != len(run_dirs):
        raise ValueError('duplicate run path')
    sidecars = {}
    for path in acquisition_sidecars or []:
        value = json.loads(path.read_text())
        if value.get('artifact_role') != 'offline_acquisition_provenance_sidecar':
            raise ValueError('unsupported acquisition sidecar')
        if value['run_id'] in sidecars:
            raise ValueError('ambiguous acquisition sidecar')
        sidecars[value['run_id']] = (path, value)
    grouped = defaultdict(list)
    sources = []
    for run in sorted(run_dirs):
        if not verify(run):
            raise ValueError(f'unverified stage: {run.name}')
        manifest = json.loads((run / 'manifest.json').read_text())
        sources.append({'run_id': run.name, 'manifest_sha256': sha256(run / 'manifest.json'),
                        'staged_rows': manifest['staged_rows'], 'quarantined_rows': manifest['quarantined_rows']})
        if run.name in sidecars:
            path, sidecar = sidecars[run.name]
            if sidecar['run_manifest_sha256'] != sha256(run / 'manifest.json'):
                raise ValueError('acquisition manifest binding mismatch')
            if sidecar['source_file']['sha256'] not in {e['sha256'] for e in manifest['raw_evidence'] if e['kind'] != 'catalog'}:
                raise ValueError('acquisition source binding mismatch')
            sources[-1]['acquisition'] = {k: sidecar.get(k) for k in (
                'source_report_id', 'source_report_id_basis', 'requested_filter_start_inclusive',
                'requested_filter_end_inclusive', 'report_filter_date_basis', 'report_filter_date_basis_evidence',
                'report_filter_date_basis_reference', 'report_filter_date_basis_reference_sha256', 'report_created_at_utc', 'report_filter_timezone',
                'offline_staged_at_utc', 'original_downloaded_at', 'complete_month_or_requested_window_proven')}
            sources[-1]['acquisition_sidecar_sha256'] = sha256(path)
        for filename in ('staged.jsonl', 'quarantine.jsonl'):
            for line in (run / filename).read_text().splitlines():
                record = json.loads(line)
                raw_items = [e for e in manifest['raw_evidence'] if e['stored_path'] == record['raw_evidence_path']]
                if len(raw_items) != 1 or raw_items[0]['kind'] != record['source_kind']:
                    raise ValueError('source kind disagrees with sealed manifest')
                _raw_record(run, record)
                grouped[identity_key(record)].append((run.resolve(), record))
    if set(sidecars) - {p.name for p in run_dirs}:
        raise ValueError('sidecar has no supplied run')
    output.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(output)
    try:
        connection.executescript('''
        CREATE TABLE reviews (identity_key TEXT PRIMARY KEY, source_kind TEXT, destination_instance TEXT,
          source_review_id TEXT, source_product_id TEXT, submitted_date TEXT, submitted_raw TEXT,
          first_moderated_date TEXT, first_moderated_raw TEXT, published_date TEXT, reported_date TEXT,
          collected_date TEXT, rating TEXT, mapping_status TEXT);
        CREATE TABLE lineage (identity_key TEXT, run_dir TEXT, manifest_sha256 TEXT, raw_relative_path TEXT,
          raw_file_sha256 TEXT, csv_record_number INTEGER, record_sha256 TEXT,
          UNIQUE(identity_key,run_dir,raw_relative_path,csv_record_number));
        CREATE TABLE excluded (identity_key TEXT PRIMARY KEY, reasons TEXT, observation_count INTEGER);
        CREATE TABLE metadata (key TEXT PRIMARY KEY, value TEXT);
        ''')
        duplicates = conflicts = excluded_observations = served = 0
        for key, observations in sorted(grouped.items()):
            reasons = set()
            hashes = {r['record_sha256'] for _, r in observations}
            if len(hashes) > 1:
                reasons.add('conflicting_identity_no_winner')
                conflicts += 1
            for _, row in observations:
                reasons.update(set(row['quarantine_reasons']) - {'duplicate_observation'})
            if reasons:
                excluded_observations += len(observations)
                connection.execute('INSERT INTO excluded VALUES (?,?,?)', (key, json.dumps(sorted(reasons)), len(observations)))
            else:
                row = observations[0][1]
                if row['source_kind'] not in ('native', 'network') or not row['review_submission_date']:
                    raise ValueError('invalid accepted source/date')
                # Validate exact calendar date; never substitute moderation or collection.
                date.fromisoformat(row['review_submission_date'])
                if row['review_submission_date'] != observed_date(row['review_submission_raw']):
                    raise ValueError('submission calendar date mismatch')
                moderation = observed_date(row['review_first_moderated_raw'])
                if (row['review_first_moderated_raw'].strip() and moderation is None) or row['review_first_moderated_date'] != moderation:
                    raise ValueError('invalid accepted moderation timestamp')
                rating = Decimal(row['rating_raw'])
                if not rating.is_finite() or rating not in (1, 2, 3, 4, 5):
                    raise ValueError('invalid accepted rating')
                connection.execute('INSERT INTO reviews VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
                    (key, row['source_kind'], row['destination_instance'], row['review_id'], row['source_product_id'],
                     row['review_submission_date'], row['review_submission_raw'], row['review_first_moderated_date'],
                     row['review_first_moderated_raw'], None, None, None, str(rating), row['catalog_join_state']))
                duplicates += len(observations) - 1
                served += 1
            for run, row in observations:
                connection.execute('INSERT INTO lineage VALUES (?,?,?,?,?,?,?)',
                    (key, str(run), sha256(run / 'manifest.json'), row['raw_evidence_path'],
                     row['raw_file_sha256'], row['csv_line'], row['record_sha256']))
        metadata = {'sources': sources, 'observations': sum(len(v) for v in grouped.values()),
                    'served_identities': served, 'excluded_identities': len(grouped) - served,
                    'excluded_observations': excluded_observations,
                    'conflicting_identities': conflicts, 'duplicate_observations_collapsed': duplicates,
                    'coverage': 'observed_only_completeness_unverified',
                    'analytical_date': 'source displayed Review Submission Date; timezone and posted equivalence unapproved',
                    'unsupported_dimensions': ['brand', 'model', 'generation', 'competitor', 'product_class', 'client_retailer'],
                    'published_reported_collected_dates': 'unknown_null_not_inferred',
                    'production_write_executed': False, 'power_bi_modified': False}
        connection.execute('INSERT INTO metadata VALUES (?,?)', ('build', json.dumps(metadata, sort_keys=True)))
        connection.commit()
    except BaseException:
        connection.close()
        output.unlink(missing_ok=True)
        raise
    connection.close()
    database_hash = sha256(output)
    output.with_suffix(output.suffix + '.sha256').write_text(database_hash + '\n')
    return {**metadata, 'database_sha256': database_hash}


def _connect(database):
    database = Path(database)
    if sha256(database) != database.with_suffix(database.suffix + '.sha256').read_text().strip():
        raise ValueError('local database seal changed')
    con = sqlite3.connect(Path(database).resolve().as_uri() + '?mode=ro', uri=True)
    con.row_factory = sqlite3.Row
    return con


def summarize(database: Path, *, start: date, end_exclusive: date, filters: dict | None = None) -> dict:
    if start >= end_exclusive:
        raise ValueError('invalid period')
    filters = filters or {}
    if set(filters) - FILTERS:
        raise ValueError('unsupported or unapproved dimension')
    if 'source_product_id' in filters and (filters.get('source_kind') not in ('native', 'network') or (filters['source_kind'] == 'network' and not filters.get('destination_instance'))):
        raise ValueError('source product filter requires its source and network destination scope')
    predicates = ['submitted_date >= ?', 'submitted_date < ?']
    values = [start.isoformat(), end_exclusive.isoformat()]
    for key, value in sorted(filters.items()):
        predicates.append(f'{key} = ?')
        values.append(value)
    with _connect(database) as con:
        rows = con.execute('SELECT identity_key,rating FROM reviews WHERE ' + ' AND '.join(predicates), values).fetchall()
    ratings = [Decimal(r['rating']) for r in rows]
    if any(not rating.is_finite() or rating not in (1, 2, 3, 4, 5) for rating in ratings):
        raise ValueError('incompatible accepted rating; rebuild from quarantined discrete-star evidence')
    buckets = Counter(int(r) for r in ratings)
    n = len(ratings)
    pct = lambda v: str(Decimal(100) * v / n) if n else None
    return {'start': start.isoformat(), 'end_exclusive': end_exclusive.isoformat(), 'filters': filters,
            'coverage': 'observed_only' if rows else 'unavailable_or_unobserved',
            'complete': False, 'observed_review_volume': len(rows) if rows else None,
            'observed_rated_volume': n if rows else None,
            'unrated_or_noninteger_count': len(rows) - n if rows else None,
            'average_rating': str(sum(ratings) / n) if n else None,
            'star_counts': {str(i): buckets[i] if rows else None for i in range(1, 6)},
            'star_percentages': {str(i): pct(buckets[i]) for i in range(1, 6)},
            'one_two_star_percentage': pct(buckets[1] + buckets[2]),
            'four_five_star_percentage': pct(buckets[4] + buckets[5]),
            'review_keys': [r['identity_key'] for r in rows]}


def monthly_trends(database, *, start, end_exclusive, filters=None):
    if start >= end_exclusive:
        raise ValueError('invalid period')
    result = []
    cursor = start
    while cursor < end_exclusive:
        following = date(cursor.year + (cursor.month == 12), cursor.month % 12 + 1, 1)
        end = min(following, end_exclusive)
        result.append(summarize(database, start=cursor, end_exclusive=end, filters=filters))
        cursor = end
    return result


def engagement_boundary(database, *, start, end_exclusive, filters=None):
    if start >= end_exclusive:
        raise ValueError('invalid period')
    boundary = date(2024, 9, 1)
    def part(left, right):
        return summarize(database, start=left, end_exclusive=right, filters=filters) if left < right else None
    return {'boundary': boundary.isoformat(), 'interpretation': 'descriptive_only_no_causality',
            'before': part(start, min(end_exclusive, boundary)),
            'after': part(max(start, boundary), end_exclusive)}


def drillthrough(database, identity: str):
    with _connect(database) as con:
        review = con.execute('SELECT * FROM reviews WHERE identity_key=?', (identity,)).fetchone()
        if review is None:
            raise KeyError('identity absent or excluded')
        lineage = con.execute('SELECT * FROM lineage WHERE identity_key=? ORDER BY run_dir,raw_relative_path,csv_record_number', (identity,)).fetchall()
    evidence = []
    for link in lineage:
        run = Path(link['run_dir'])
        if sha256(run / 'manifest.json') != link['manifest_sha256'] or not verify(run):
            raise ValueError('source seal changed')
        path = (run / link['raw_relative_path']).resolve()
        if not path.is_relative_to(run.resolve()) or sha256(path) != link['raw_file_sha256']:
            raise ValueError('raw lineage changed')
        _, rows = csv_rows(path)
        raw = rows[link['csv_record_number'] - 2]
        if _row_hash(raw) != link['record_sha256']:
            raise ValueError('raw record changed')
        evidence.append({'lineage': dict(link), 'raw_review': raw})
    return {'review': dict(review), 'evidence': evidence, 'visibility': 'local_sensitive_do_not_commit'}


def source_destination_summaries(database, *, start, end_exclusive):
    """Exact source destinations only; no client-retailer crosswalk is inferred."""
    with _connect(database) as con:
        groups = con.execute('SELECT DISTINCT source_kind,destination_instance FROM reviews ORDER BY source_kind,destination_instance').fetchall()
    return [summarize(database, start=start, end_exclusive=end_exclusive,
                      filters={'source_kind': r['source_kind'], 'destination_instance': r['destination_instance']})
            for r in groups]


def validate_aggregates(overall, monthly, by_source, by_destination):
    """Reconcile observed partitions only; missing coverage stays null in outputs."""
    volume = overall['observed_review_volume'] or 0
    rated = overall['observed_rated_volume'] or 0
    checks = {
        'monthly_volume_reconciles': sum(r['observed_review_volume'] or 0 for r in monthly) == volume,
        'source_volume_reconciles': sum(r['observed_review_volume'] or 0 for r in by_source.values()) == volume,
        'destination_volume_reconciles': sum(r['observed_review_volume'] or 0 for r in by_destination) == volume,
        'rating_buckets_reconcile': sum(v or 0 for v in overall['star_counts'].values()) == rated,
        'drillthrough_keys_match_volume': len(overall['review_keys']) == volume,
        'drillthrough_keys_unique': len(set(overall['review_keys'])) == volume,
    }
    expected_mean = str(sum(Decimal(star) * (count or 0) for star, count in overall['star_counts'].items()) / rated) if rated else None
    checks['average_rating_reconciles'] = overall['average_rating'] == expected_mean
    if not all(checks.values()):
        raise ValueError('observed aggregate acceptance failed: ' + ', '.join(k for k,v in checks.items() if not v))
    return {'checks': checks, 'scope': 'observed source identities only; not client completeness acceptance'}
