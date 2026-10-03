#!/usr/bin/env python3
"""Write aggregate-only offline acceptance evidence for the local PBIP candidate."""
import csv
import hashlib
import json
import pathlib
from collections import Counter, defaultdict

PROJECT = pathlib.Path(__file__).resolve().parent
ROOT = PROJECT.parents[1]
BUNDLE = ROOT / 'data/raw/unified_v2_integration/full_v2_2026-10-03'
REPORT = PROJECT / 'KiddeV2UnifiedLocal.Report/definition/pages'


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


receipt = json.loads((PROJECT / 'BUILD_RECEIPT.json').read_text())
assert digest(BUNDLE / 'manifest.json') == receipt['source_bundle_manifest_sha256']
for name, expected in receipt['source_csv_sha256'].items():
    assert digest(BUNDLE / name) == expected
with (BUNDLE / 'CanonicalReview.csv').open(newline='', encoding='utf-8-sig') as handle:
    native = list(csv.DictReader(handle))
with (BUNDLE / 'ReviewDestination.csv').open(newline='', encoding='utf-8-sig') as handle:
    network = list(csv.DictReader(handle))
assert len(native) == len({row['canonical_review_key'] for row in native}) == 4450
assert len(network) == len({row['destination_observation_key'] for row in network}) == 909
assert all(not row['canonical_review_key'] for row in network)

periods = {}
for label, selected in {
    'pre_truepoint': [row for row in native if row['ui_displayed_posted_date'] < '2024-09-01'],
    'truepoint_period': [row for row in native if row['ui_displayed_posted_date'] >= '2024-09-01'],
}.items():
    ratings = [int(row['rating']) for row in selected]
    periods[label] = {
        'review_volume': len(ratings),
        'rating_sum': sum(ratings),
        'average_rating': sum(ratings) / len(ratings),
        'one_two_star_count': sum(value in (1, 2) for value in ratings),
        'one_two_star_fraction': sum(value in (1, 2) for value in ratings) / len(ratings),
        'four_five_star_count': sum(value in (4, 5) for value in ratings),
        'four_five_star_fraction': sum(value in (4, 5) for value in ratings) / len(ratings),
    }
assert (periods['pre_truepoint']['review_volume'], periods['truepoint_period']['review_volume']) == (1355, 3095)

inventory_path = PROJECT / 'VISUAL_INVENTORY.json'
inventory = json.loads(inventory_path.read_text())
visuals = inventory['visuals']
assert len(visuals) == sum(receipt['visual_counts'].values()) == len(list(REPORT.rglob('visual.json')))
assert len(receipt['pages']) == 6
assert all(not visual['actual_visual_inspection'] for visual in visuals)
out_of_bounds = 0
overlap_pairs = 0
for page_file in REPORT.glob('*/page.json'):
    page = json.loads(page_file.read_text())
    page_visuals = [visual for visual in visuals if visual['page'] == page['displayName']]
    for index, visual in enumerate(page_visuals):
        box = visual['position']
        if box['x'] < 0 or box['y'] < 0 or box['x'] + box['width'] > page['width'] or box['y'] + box['height'] > page['height']:
            out_of_bounds += 1
        for other in page_visuals[index + 1:]:
            second = other['position']
            width = max(0, min(box['x'] + box['width'], second['x'] + second['width']) - max(box['x'], second['x']))
            height = max(0, min(box['y'] + box['height'], second['y'] + second['height']) - max(box['y'], second['y']))
            if width * height:
                overlap_pairs += 1
assert out_of_bounds == overlap_pairs == 0

status = [
    ('Power BI actually renders', 'unverified', 'No Windows Power BI Desktop runtime or local render was available.'),
    ('Every page visually inspected', 'unverified', 'All six page definitions inspected statically; no rendered pages.'),
    ('Main slicers work', 'unverified', 'Field bindings and sync groups are present; interactive behavior untested.'),
    ('Trend chart works', 'unverified', 'Monthly source math and fields reconcile; chart rendering/interaction untested.'),
    ('Jan 2024-present works', 'unverified', 'The source cohort/date table cover the period; Desktop date interaction untested.'),
    ('Sep 1 2024 comparison works', 'unverified', 'Both periods and four measures reconcile offline; visual behavior untested.'),
    ('Rating math reconciles', 'passed', '4,450 native ratings sum to 12,100; 33 observed monthly buckets and saved aggregates reconcile.'),
    ('Review volume uses distinct canonical reviews', 'passed', 'Scoped primary native measure counts 4,450 distinct source candidate keys; network destinations are excluded. All-source canonical total remains unknown.'),
    ('Drillthrough works', 'unverified', 'Candidate fields configured; matching source-field and Desktop interaction checks outstanding.'),
    ('Source limitations explicit', 'passed', 'Visible coverage notes disclose archive, network, Amazon, Walmart, other retailers, and non-ingested Connections count.'),
    ('Native/network double-counting prevented', 'passed', 'Facts, date axes, measures and counts remain separate; no combined review-volume measure.'),
    ('No broken visuals', 'unverified', 'Official schemas and static geometry pass; Desktop rendering could still reveal blank, clipped or broken visuals.'),
    ('No unexplained percentages', 'passed', 'Star-share denominator disclosed as rated native reviews; selected metric has dynamic percent format.'),
    ('No misleading zeros', 'passed', 'Empty-selection ratio denominator remains blank; absent star within nonempty cohort is zero; unknown coverage remains null.'),
]
passed = sum(item[1] == 'passed' for item in status)
assert passed == 6 and len(status) == 14
qa = {
    'source_bundle_manifest_sha256': receipt['source_bundle_manifest_sha256'],
    'build_receipt_sha256': digest(PROJECT / 'BUILD_RECEIPT.json'),
    'visual_inventory_sha256': digest(inventory_path),
    'project_pages': len(receipt['pages']),
    'project_visuals': len(visuals),
    'visual_field_references': sum(len(visual['fields']) for visual in visuals),
    'extended_reference_audit': 'exports/monday_powerbi_structure_2026-10-03.json',
    'schema_validation_receipt': 'exports/powerbi_monday_autonomous_schema_2026-10-03.json',
    'actual_visual_inspection': False,
    'desktop_render_verified': False,
    'qa_pdf_path': None,
    'static_geometry': {'overlap_pairs': overlap_pairs, 'out_of_bounds': out_of_bounds},
    'native': {
        'distinct_source_candidates': len(native),
        'rating_sum': sum(int(row['rating']) for row in native),
        'average_rating': sum(int(row['rating']) for row in native) / len(native),
        'ui_posted_min': min(row['ui_displayed_posted_date'] for row in native),
        'ui_posted_max': max(row['ui_displayed_posted_date'] for row in native),
        'moderation_status_counts': dict(sorted(Counter(row['source_moderation_status'] for row in native).items())),
        'cohort_filter_basis': 'source UI submission filter',
        'chart_axis_basis': 'UI displayed Posted date; submission equivalence unverified',
    },
    'prepost_native_ui_posted': periods,
    'network': {'destination_observations': len(network), 'approved_canonical_links': 0, 'all_source_canonical_customer_count': None},
    'internal_review_gates': [{'gate': gate, 'status': state, 'evidence': evidence} for gate, state, evidence in status],
    'gate_evidence_completion': {'passed': passed, 'unverified': len(status) - passed, 'failed': 0, 'denominator': len(status), 'fraction': f'{passed}/{len(status)}', 'percent': 100 * passed / len(status), 'is_readiness_probability': False},
}
(PROJECT / 'QA_RECEIPT.json').write_text(json.dumps(qa, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
print(json.dumps({'pages': qa['project_pages'], 'visuals': qa['project_visuals'], 'gate_evidence_fraction': qa['gate_evidence_completion']['fraction'], 'rendered': False}))
