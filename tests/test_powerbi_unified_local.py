"""Static acceptance checks for the unpublished unified Power BI candidate."""
import csv
import hashlib
import json
import pathlib
import re
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
PROJECT = ROOT / 'powerbi/KiddeV2UnifiedLocal'
REPORT = PROJECT / 'KiddeV2UnifiedLocal.Report/definition'
MODEL = PROJECT / 'KiddeV2UnifiedLocal.SemanticModel/definition'
BUNDLE = ROOT / 'data/raw/unified_v2_integration/full_v2_2026-10-03'


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


class UnifiedLocalPowerBITests(unittest.TestCase):
    def setUp(self):
        if not (PROJECT / 'BUILD_RECEIPT.json').is_file():
            self.skipTest('local PBIP candidate unavailable')
        self.receipt = json.loads((PROJECT / 'BUILD_RECEIPT.json').read_text())
        self.pages = {json.loads(path.read_text())['displayName']: path.parent for path in (REPORT / 'pages').glob('*/page.json')}

    def test_six_pages_and_distinct_fact_date_relationships(self):
        self.assertEqual(set(self.pages), {'Review Performance', 'Product Comparison', 'Product Explorer', 'Customer Voice', 'Review Explorer', 'Insights & Opportunities'})
        relationships = (MODEL / 'relationships.tmdl').read_text()
        self.assertIn('CanonicalReview.ui_displayed_posted_date\n\ttoColumn: NativeDate.date', relationships)
        self.assertIn('ReviewDestination.review_submission_date\n\ttoColumn: NetworkDate.date', relationships)
        self.assertNotIn('ReviewDestination.canonical_review_key', relationships)
        self.assertNotIn('CanonicalReview.review_submission_date', relationships)

    def test_visual_fields_exist_and_grains_are_not_summed(self):
        table_text = {path.stem: path.read_text() for path in (MODEL / 'tables').glob('*.tmdl')}
        referenced = []
        for path in (REPORT / 'pages').rglob('visual.json'):
            visual = json.loads(path.read_text())
            for state in visual.get('visual', {}).get('query', {}).get('queryState', {}).values():
                for projection in state.get('projections', []):
                    for kind, field in projection['field'].items():
                        table = field['Expression']['SourceRef']['Entity']
                        column = field['Property']
                        referenced.append((table, column, kind))
                        self.assertIn(table, table_text)
                        marker = '\tmeasure ' if kind == 'Measure' else '\tcolumn '
                        self.assertTrue(marker + column in table_text[table] or marker + "'" + column + "'" in table_text[table])
        self.assertGreater(len(referenced), 60)
        self.assertIn(('NativeDate', 'month_start', 'Column'), referenced)
        self.assertIn(('ReviewDestination', 'destination_instance', 'Column'), referenced)
        native = table_text['CanonicalReview']
        network = table_text['ReviewDestination']
        self.assertIn('DISTINCTCOUNT(CanonicalReview[canonical_review_key])', native)
        self.assertIn('DISTINCTCOUNT(ReviewDestination[destination_observation_key])', network)
        self.assertNotRegex(native + network, r'\[Review Volume\]\s*\+\s*\[Network Destination Observations\]')
        self.assertEqual(sum(self.receipt['visual_counts'].values()), len(list((REPORT / 'pages').rglob('visual.json'))))

    def test_prepost_metrics_and_drillthrough(self):
        page = self.pages['Insights & Opportunities']
        found = False
        for path in page.rglob('visual.json'):
            visual = json.loads(path.read_text())
            fields = [(kind, item['Property']) for state in visual.get('visual', {}).get('query', {}).get('queryState', {}).values() for projection in state.get('projections', []) for kind, item in projection['field'].items()]
            if ('Column', 'boundary_period') in fields:
                self.assertTrue({('Measure', 'Review Volume'), ('Measure', 'Average Rating'), ('Measure', '1–2 Star %'), ('Measure', '4–5 Star %')} <= set(fields))
                found = True
        self.assertTrue(found)
        page = json.loads((self.pages['Review Explorer'] / 'page.json').read_text())
        field = page['pageBinding']['parameters'][0]['fieldExpr']['Column']
        self.assertEqual(field['Expression']['SourceRef']['Entity'], 'CanonicalReview')
        self.assertEqual(field['Property'], 'source_product_id')

    def test_page_one_comparison_and_explorer_source_ids(self):
        page_one = list((self.pages['Review Performance'] / 'visuals').rglob('visual.json'))
        fields = []
        for path in page_one:
            visual = json.loads(path.read_text())
            for state in visual.get('visual', {}).get('query', {}).get('queryState', {}).values():
                for projection in state.get('projections', []):
                    fields.extend((kind, value['Property']) for kind, value in projection['field'].items())
        self.assertIn(('Column', 'Compare by'), fields)
        self.assertIn(('Measure', 'Selected Metric Value'), fields)
        explorer = list((self.pages['Review Explorer'] / 'visuals').rglob('visual.json'))
        source_ids = set()
        for path in explorer:
            visual = json.loads(path.read_text())
            for state in visual.get('visual', {}).get('query', {}).get('queryState', {}).values():
                for projection in state.get('projections', []):
                    for value in projection['field'].values():
                        if value['Property'] == 'external_review_id':
                            source_ids.add(value['Expression']['SourceRef']['Entity'])
        self.assertEqual(source_ids, {'CanonicalReview', 'ReviewDestination'})
        self.assertTrue(any('NetworkDate' in path.read_text() for path in explorer))
        self.assertTrue(any('ReviewDestination' in path.read_text() and 'rating' in path.read_text() for path in explorer))

    def test_offline_rating_and_monthly_trend_math(self):
        if not (BUNDLE / 'CanonicalReview.csv').is_file():
            self.skipTest('ignored local source bundle unavailable')
        with (BUNDLE / 'CanonicalReview.csv').open(encoding='utf-8-sig', newline='') as handle:
            rows = list(csv.DictReader(handle))
        before = [int(r['rating']) for r in rows if r['ui_displayed_posted_date'] < '2024-09-01']
        after = [int(r['rating']) for r in rows if r['ui_displayed_posted_date'] >= '2024-09-01']
        self.assertEqual((len(before), sum(before), sum(v in (1, 2) for v in before), sum(v in (4, 5) for v in before)), (1355, 4210, 618, 713))
        self.assertEqual((len(after), sum(after), sum(v in (1, 2) for v in after), sum(v in (4, 5) for v in after)), (3095, 7890, 1850, 1163))
        self.assertEqual(sum(before) + sum(after), 12100)
        by_month = {}
        for row in rows:
            by_month.setdefault(row['ui_displayed_posted_date'][:7], []).append(int(row['rating']))
        with (BUNDLE / 'NativeMonthlyTrend.csv').open(encoding='utf-8-sig', newline='') as handle:
            trend = list(csv.DictReader(handle))
        self.assertEqual(len(by_month), 33)
        self.assertEqual(len(trend), 34)
        for item in trend:
            month = item['month'][:7]
            ratings = by_month.get(month, [])
            if not ratings:
                self.assertEqual(month, '2026-10')
                self.assertEqual(item['observed_review_volume'], '')
                continue
            self.assertEqual(int(item['observed_review_volume']), len(ratings))
            self.assertAlmostEqual(float(item['average_rating']), sum(ratings) / len(ratings))
            for column, stars in [('one_star_percentage', {1}), ('one_two_star_percentage', {1, 2}), ('four_five_star_percentage', {4, 5}), ('five_star_percentage', {5})]:
                self.assertAlmostEqual(float(item[column]), 100 * sum(v in stars for v in ratings) / len(ratings))

    def test_power_query_import_contract(self):
        if not (BUNDLE / 'CanonicalReview.csv').is_file():
            self.skipTest('ignored local source bundle unavailable')
        for table in ('CanonicalReview', 'ReviewDestination', 'NativeDate', 'NetworkDate', 'SourceProduct', 'Coverage'):
            self.assertTrue((BUNDLE / (table + '.csv')).read_bytes().startswith(b'\xef\xbb\xbf'))
            tmdl = (MODEL / 'tables' / (table + '.tmdl')).read_text()
            self.assertIn('Encoding=65001', tmdl)
            self.assertIn('Table.TransformColumnNames(Headers, each Text.Replace(_, Character.FromNumber(65279), ""))', tmdl)
            self.assertIn('if value = "" then null else value', tmdl)
            self.assertIn('Table.TransformColumnTypes(Normalized,', tmdl)
        native = (MODEL / 'tables/CanonicalReview.tmdl').read_text()
        self.assertIn('{"ui_displayed_posted_date", type date}', native)
        self.assertIn('{"rating", Int64.Type}', native)
        self.assertIn('formatStringDefinition = IF(SELECTEDVALUE(MetricSelector[Metric])', native)
        self.assertIn('"0.0%"', native)
        self.assertIn('KEEPFILTERS(CanonicalReview[rating]=1)', native)
        self.assertIn('DIVIDE(COALESCE(', native)
        network = (MODEL / 'tables/ReviewDestination.tmdl').read_text()
        self.assertIn('{"review_submission_date", type date}', network)
        # Mixed 0/False provenance flags are imported as text and never drive KPI measures.
        self.assertIn('{"cross_source_identity_verified", type text}', native)
        self.assertIn('{"is_canonical_review_count_eligible", type text}', network)

    def test_sealed_bundle_receipt_and_counts(self):
        if not (BUNDLE / 'manifest.json').is_file():
            self.skipTest('ignored local source bundle unavailable')
        self.assertEqual(sha(BUNDLE / 'manifest.json'), self.receipt['source_bundle_manifest_sha256'])
        for filename, digest in self.receipt['source_csv_sha256'].items():
            self.assertEqual(sha(BUNDLE / filename), digest)
        for table, expected, key in [('CanonicalReview', 4450, 'canonical_review_key'), ('ReviewDestination', 909, 'destination_observation_key')]:
            with (BUNDLE / (table + '.csv')).open(encoding='utf-8-sig', newline='') as handle:
                rows = list(csv.DictReader(handle))
            self.assertEqual(len(rows), expected)
            self.assertEqual(len({row[key] for row in rows}), expected)
            if table == 'ReviewDestination':
                self.assertTrue(all(not row['canonical_review_key'] for row in rows))
        self.assertFalse(self.receipt['runtime_render_verified'])

    def test_source_scoped_star_schema_and_date_keys(self):
        if not (BUNDLE / 'CanonicalReview.csv').is_file():
            self.skipTest('ignored local source bundle unavailable')
        def load(name):
            with (BUNDLE / (name + '.csv')).open(encoding='utf-8-sig', newline='') as handle:
                return list(csv.DictReader(handle))
        native, network, products = load('CanonicalReview'), load('ReviewDestination'), load('SourceProduct')
        native_dates, network_dates = load('NativeDate'), load('NetworkDate')
        product_keys = {row['source_product_key'] for row in products}
        self.assertEqual(len(product_keys), len(products))
        self.assertEqual({row['source_name'] for row in native}, {'bazaarvoice_native_ui'})
        self.assertEqual({row['canonical_identity_scope'] for row in native}, {'native_source_candidate_only'})
        self.assertEqual({row['source_kind'] for row in network}, {'network'})
        self.assertTrue(all(row['source_product_key'] in product_keys for row in native + network))
        self.assertTrue(all(not row['canonical_review_key'] for row in network))
        self.assertEqual(len({row['canonical_review_key'] for row in native}), 4450)
        self.assertEqual(len({row['destination_observation_key'] for row in network}), 909)
        native_date_keys = {row['date'] for row in native_dates}
        network_date_keys = {row['date'] for row in network_dates}
        self.assertEqual(len(native_date_keys), len(native_dates))
        self.assertEqual(len(network_date_keys), len(network_dates))
        self.assertTrue(all(row['ui_displayed_posted_date'] in native_date_keys for row in native))
        self.assertTrue(all(row['review_submission_date'] in network_date_keys for row in network))
        self.assertGreaterEqual(min(native_date_keys), '2024-01-01')
        self.assertEqual(len({int(row['rating']) for row in native}), 5)
        self.assertTrue(all(1 <= int(row['rating']) <= 5 for row in native + network))
        relationships = (MODEL / 'relationships.tmdl').read_text()
        self.assertEqual(relationships.count('relationship '), 4)
        self.assertEqual(relationships.count('crossFilteringBehavior: oneDirection'), 4)
        self.assertNotIn('crossFilteringBehavior: bothDirections', relationships)
        self.assertNotIn('CanonicalReview.canonical_review_key\n\ttoColumn: ReviewDestination', relationships)


    def test_rating_first_selector_and_parameter_expansion(self):
        native = (MODEL / 'tables/CanonicalReview.tmdl').read_text()
        self.assertIn('SELECTEDVALUE(MetricSelector[Metric],"Average Rating")', native)
        for title in ['Review Performance', 'Product Comparison']:
            visuals = [json.loads(p.read_text())['visual'] for p in self.pages[title].rglob('visual.json')]
            selectors = [v for v in visuals if v['visualType'] == 'slicer' and 'MetricSelector' in json.dumps(v)]
            self.assertEqual(len(selectors), 1)
            self.assertIn("'Average Rating'", json.dumps(selectors[0]))
            self.assertIn('singleSelect', selectors[0]['objects']['selection'][0]['properties'])
            for v in visuals:
                if v['visualType'] not in {'lineChart', 'clusteredBarChart'}:
                    continue
                state = v['query']['queryState']
                self.assertEqual(state['Y']['projections'][0]['field']['Measure']['Property'], 'Selected Metric Value')
                role = 'Series' if v['visualType'] == 'lineChart' else 'Category'
                self.assertEqual(state[role]['fieldParameters'][0]['parameterExpr']['Column']['Property'], 'Compare by')
                self.assertEqual(state[role]['projections'][0]['field']['Column']['Property'], 'source_brand')
                if role == 'Series':
                    self.assertEqual(v['query']['sortDefinition']['sort'][0]['direction'], 'Ascending')

    def test_status_sync_and_native_evidence_grain(self):
        groups = []
        for page in self.pages.values():
            for p in page.rglob('visual.json'):
                v = json.loads(p.read_text())['visual']
                if v['visualType'] == 'slicer' and 'source_moderation_status' in json.dumps(v):
                    groups.append(v['syncGroup']['groupName'])
        self.assertEqual(len(groups), 6)
        self.assertEqual(len(set(groups)), 1)
        for title in ['Customer Voice', 'Review Explorer']:
            found = False
            for p in self.pages[title].rglob('visual.json'):
                v = json.loads(p.read_text())['visual']
                if v['visualType'] == 'tableEx' and 'CanonicalReview' in json.dumps(v) and 'review_text' in json.dumps(v):
                    self.assertIn('external_review_id', json.dumps(v)); found = True
            self.assertTrue(found)
        page = json.loads((self.pages['Review Explorer'] / 'page.json').read_text())
        fields = {p['fieldExpr']['Column']['Property'] for p in page['pageBinding']['parameters']}
        self.assertTrue({'source_brand', 'source_product_class', 'source_moderation_status', 'boundary_period', 'month_start', 'source_product_id'} <= fields)

    def test_page_bounds_and_source_field_parameters(self):
        tables = {p.stem: p.read_text() for p in (MODEL / 'tables').glob('*.tmdl')}
        for page in self.pages.values():
            spec = json.loads((page / 'page.json').read_text())
            for p in page.rglob('visual.json'):
                v = json.loads(p.read_text()); pos = v['position']
                self.assertGreaterEqual(pos['x'], 0); self.assertGreaterEqual(pos['y'], 0)
                self.assertLessEqual(pos['x'] + pos['width'], spec['width'])
                self.assertLessEqual(pos['y'] + pos['height'], spec['height'])
                for state in v['visual'].get('query', {}).get('queryState', {}).values():
                    for param in state.get('fieldParameters', []):
                        col = param['parameterExpr']['Column']; t = col['Expression']['SourceRef']['Entity']
                        self.assertIn('ParameterMetadata', tables[t]); self.assertIn('groupByColumn', tables[t])
        comparison = tables['Compare by']
        self.assertNotIn('Generation', comparison); self.assertNotIn('NAMEOF(CanonicalReview[model', comparison)


    def test_qa_receipt_bound_to_current_build(self):
        qa = json.loads((PROJECT / 'QA_RECEIPT.json').read_text())
        self.assertEqual(qa['build_receipt_sha256'], sha(PROJECT / 'BUILD_RECEIPT.json'))
        self.assertEqual(qa['visual_inventory_sha256'], sha(PROJECT / 'VISUAL_INVENTORY.json'))
        self.assertEqual(qa['project_visuals'], len(list((REPORT / 'pages').rglob('visual.json'))))
        self.assertFalse(qa['desktop_render_verified'])
        text = '\n'.join(p.read_text() for p in self.pages['Insights & Opportunities'].rglob('visual.json'))
        self.assertIn('not affected by slicers', text)

if __name__ == '__main__':
    unittest.main()
