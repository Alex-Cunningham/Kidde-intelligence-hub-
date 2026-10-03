#!/usr/bin/env python3
"""Build the local, unpublished six-page V2 candidate from the sealed unified bundle."""
import csv
import hashlib
import json
import pathlib
import shutil

ROOT = pathlib.Path(__file__).resolve().parents[2]
DATA = ROOT / 'data/raw/unified_v2_integration/full_v2_2026-10-03'
OUT = ROOT / 'powerbi/KiddeV2UnifiedLocal'
NAME = 'KiddeV2UnifiedLocal'
SCHEMA = 'https://developer.microsoft.com/json-schemas/fabric'
TABLES = ['CanonicalReview', 'ReviewDestination', 'NativeDate', 'NetworkDate', 'SourceProduct', 'Coverage']
for filename in [*(name + '.csv' for name in TABLES), 'manifest.json']:
    if not (DATA / filename).is_file():
        raise FileNotFoundError(DATA / filename)
OUT.mkdir(parents=True, exist_ok=True)

def write_json(relative, value):
    path = OUT / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')

def write_text(relative, value):
    path = OUT / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(value, encoding='utf-8')

def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

headers = {}
for table in TABLES:
    with (DATA / (table + '.csv')).open(encoding='utf-8-sig', newline='') as handle:
        headers[table] = next(csv.reader(handle))
required = {
    'CanonicalReview': {'canonical_review_key', 'ui_displayed_posted_date', 'rating', 'source_product_id', 'source_brand', 'source_product_class', 'retailer', 'review_title', 'review_text', 'source_moderation_status'},
    'ReviewDestination': {'destination_observation_key', 'canonical_review_key', 'canonical_link_status', 'review_submission_date', 'rating', 'destination_instance', 'source_product_id', 'review_title', 'review_text'},
    'NativeDate': {'date', 'month_start', 'boundary_period'},
    'NetworkDate': {'date', 'month_start'},
    'SourceProduct': {'source_product_key', 'source_product_id', 'identity_approval'},
    'Coverage': {'scope', 'observed_count', 'canonical_customer_count', 'complete', 'date_basis'},
}
for table, names in required.items():
    missing = names - set(headers[table])
    if missing:
        raise ValueError(f'{table} missing {sorted(missing)}')

write_json(NAME + '.pbip', {'$schema': SCHEMA + '/pbip/pbipProperties/1.0.0/schema.json', 'version': '1.0', 'artifacts': [{'report': {'path': NAME + '.Report'}}], 'settings': {'enableAutoRecovery': True}})
write_json(NAME + '.Report/definition.pbir', {'$schema': SCHEMA + '/item/report/definitionProperties/2.0.0/schema.json', 'version': '4.0', 'datasetReference': {'byPath': {'path': '../' + NAME + '.SemanticModel'}}})
write_json(NAME + '.SemanticModel/definition.pbism', {'$schema': SCHEMA + '/item/semanticModel/definitionProperties/1.0.0/schema.json', 'version': '4.2', 'settings': {'qnaEnabled': False}})
write_text(NAME + '.SemanticModel/definition/database.tmdl', 'database KiddeV2UnifiedLocal\n\tcompatibilityLevel: 1702\n\tcompatibilityMode: powerBI\n\tlanguage: 1033\n')
write_text(NAME + '.SemanticModel/definition/model.tmdl', 'model Model\n\tculture: en-US\n\tdefaultPowerBIDataSourceVersion: powerBI_V3\n\tsourceQueryCulture: en-US\n\n' + ''.join('ref table ' + table + '\n' for table in TABLES) + 'ref table MetricSelector\nref table \'Compare by\'\n')
write_text(NAME + '.SemanticModel/definition/expressions.tmdl', f'expression CSVRoot = "{DATA.as_posix()}" meta [IsParameterQuery=true, Type="Text", IsParameterQueryRequired=true]\n')
write_text(NAME + '.SemanticModel/definition/relationships.tmdl', "relationship 'Native UI Posted date'\n\tfromColumn: CanonicalReview.ui_displayed_posted_date\n\ttoColumn: NativeDate.date\n\tcrossFilteringBehavior: oneDirection\n\nrelationship 'Network CSV Submission date'\n\tfromColumn: ReviewDestination.review_submission_date\n\ttoColumn: NetworkDate.date\n\tcrossFilteringBehavior: oneDirection\n\nrelationship 'Native source product'\n\tfromColumn: CanonicalReview.source_product_key\n\ttoColumn: SourceProduct.source_product_key\n\tcrossFilteringBehavior: oneDirection\n\nrelationship 'Network source product'\n\tfromColumn: ReviewDestination.source_product_key\n\ttoColumn: SourceProduct.source_product_key\n\tcrossFilteringBehavior: oneDirection\n")

DATE_FIELDS = {'date', 'month_start', 'ui_displayed_posted_date', 'review_submission_date', 'review_date', 'review_submitted_at', 'review_published_at', 'review_first_moderated_date'}
INTEGER_FIELDS = {'rating', 'year', 'month', 'observed_count', 'source_page_number', 'source_card_ordinal'}
HIDDEN_FIELDS = {'canonical_review_key', 'destination_observation_key', 'external_review_id', 'review_key', 'source_page_sha256', 'source_record_sha256', 'product_evidence_sha256'}
NATIVE_MEASURES = [
    ('Review Volume', 'IF(COUNTROWS(CanonicalReview)=0,BLANK(),DISTINCTCOUNT(CanonicalReview[canonical_review_key]))', '#,##0'),
    ('Average Rating', 'AVERAGE(CanonicalReview[rating])', '0.00'),
    ('Rated Review Volume', 'COUNT(CanonicalReview[rating])', '#,##0'),
    ('Native Retailers Represented', 'CALCULATE(DISTINCTCOUNT(CanonicalReview[retailer]),KEEPFILTERS(NOT ISBLANK(CanonicalReview[retailer])))', '#,##0'),
    ('1-Star %', 'DIVIDE(COALESCE(CALCULATE([Rated Review Volume],KEEPFILTERS(CanonicalReview[rating]=1)),0),[Rated Review Volume])', '0.0%'),
    ('1–2 Star %', 'DIVIDE(COALESCE(CALCULATE([Rated Review Volume],KEEPFILTERS(CanonicalReview[rating] IN {1,2})),0),[Rated Review Volume])', '0.0%'),
    ('4–5 Star %', 'DIVIDE(COALESCE(CALCULATE([Rated Review Volume],KEEPFILTERS(CanonicalReview[rating] IN {4,5})),0),[Rated Review Volume])', '0.0%'),
    ('5-Star %', 'DIVIDE(COALESCE(CALCULATE([Rated Review Volume],KEEPFILTERS(CanonicalReview[rating]=5)),0),[Rated Review Volume])', '0.0%'),
    ('Selected Metric Value', 'SWITCH(SELECTEDVALUE(MetricSelector[Metric],"Average Rating"),"Average Rating",[Average Rating],"Review Volume",[Review Volume],"1-Star %",[1-Star %],"1–2 Star %",[1–2 Star %],"4–5 Star %",[4–5 Star %],"5-Star %",[5-Star %],BLANK())', '0.00'),
]
NETWORK_MEASURES = [('Network Destination Observations', 'IF(COUNTROWS(ReviewDestination)=0,BLANK(),DISTINCTCOUNT(ReviewDestination[destination_observation_key]))', '#,##0'), ('Network Destinations Represented', 'CALCULATE(DISTINCTCOUNT(ReviewDestination[destination_instance]),KEEPFILTERS(NOT ISBLANK(ReviewDestination[destination_instance])))', '#,##0'), ('Network Average Rating', 'AVERAGE(ReviewDestination[rating])', '0.00')]
for table in TABLES:
    cols = headers[table]
    selected = ', '.join('"' + column + '"' for column in cols)
    typed = ', '.join('{"' + column + '", ' + ('type date' if column in DATE_FIELDS else 'Int64.Type' if column in INTEGER_FIELDS else 'type text') + '}' for column in cols)
    m = f'''let
    Source = Csv.Document(File.Contents(CSVRoot & "/{table}.csv"), [Delimiter=",", Encoding=65001, QuoteStyle=QuoteStyle.Csv]),
    Headers = Table.PromoteHeaders(Source, [PromoteAllScalars=true]),
    CleanHeaders = Table.TransformColumnNames(Headers, each Text.Replace(_, Character.FromNumber(65279), "")),
    Selected = Table.SelectColumns(CleanHeaders, {{{selected}}}),
    Normalized = Table.TransformColumns(Selected, List.Transform(Table.ColumnNames(Selected), (column) => {{column, (value) => if value = "" then null else value, type nullable text}})),
    Typed = Table.TransformColumnTypes(Normalized, {{{typed}}}, "en-US")
in
    Typed'''
    lines = ['table ' + table]
    for name, formula, fmt in NATIVE_MEASURES if table == 'CanonicalReview' else NETWORK_MEASURES if table == 'ReviewDestination' else []:
        lines.append("\tmeasure '" + name + "' = " + formula)
        if name == 'Selected Metric Value':
            lines.append('\t\tformatStringDefinition = IF(SELECTEDVALUE(MetricSelector[Metric]) IN {"1-Star %","1–2 Star %","4–5 Star %","5-Star %"},"0.0%",IF(SELECTEDVALUE(MetricSelector[Metric],"Average Rating")="Average Rating","0.00","#,##0"))')
        else:
            lines.append('\t\tformatString: ' + fmt)
    for column in cols:
        dtype = 'dateTime' if column in DATE_FIELDS else 'int64' if column in INTEGER_FIELDS else 'string'
        lines.extend(['\tcolumn ' + column, '\t\tdataType: ' + dtype, '\t\tsummarizeBy: none', '\t\tsourceColumn: ' + column])
        if column in HIDDEN_FIELDS:
            lines.append('\t\tisHidden')
        if column in DATE_FIELDS:
            lines.append('\t\tformatString: yyyy-MM-dd')
    lines.extend(['\tpartition ' + table + ' = m', '\t\tmode: import', '\t\tsource ='])
    lines.extend('\t\t\t' + line for line in m.splitlines())
    write_text(NAME + f'.SemanticModel/definition/tables/{table}.tmdl', '\n'.join(lines) + '\n')
write_text(NAME + '.SemanticModel/definition/tables/MetricSelector.tmdl', '''table MetricSelector

\tcolumn Metric
\t\tdataType: string
\t\tsummarizeBy: none
\t\tsourceColumn: [Metric]
\t\tsortByColumn: Ordinal

\tcolumn Ordinal
\t\tdataType: int64
\t\tisHidden
\t\tsummarizeBy: none
\t\tsourceColumn: [Ordinal]

\tpartition MetricSelector = calculated
\t\tmode: import
\t\tsource = DATATABLE("Metric",STRING,"Ordinal",INTEGER,{{"Average Rating",0},{"Review Volume",1},{"1-Star %",2},{"1–2 Star %",3},{"4–5 Star %",4},{"5-Star %",5}})
''')
write_text(NAME + '.SemanticModel/definition/tables/Compare by.tmdl', '''table 'Compare by'

\tcolumn 'Compare by Order'
\t\tdataType: int64
\t\tisHidden
\t\tformatString: 0
\t\tsummarizeBy: sum
\t\tsourceColumn: [Value3]

\tcolumn 'Compare by Fields'
\t\tdataType: string
\t\tisHidden
\t\tsummarizeBy: none
\t\tsourceColumn: [Value2]
\t\tsortByColumn: 'Compare by Order'
\t\textendedProperty ParameterMetadata = {"version":3,"kind":2}

\tcolumn 'Compare by'
\t\tdataType: string
\t\tsummarizeBy: none
\t\tsourceColumn: [Value1]
\t\tsortByColumn: 'Compare by Order'
\t\trelatedColumnDetails
\t\t\tgroupByColumn: 'Compare by Fields'

\tpartition 'Compare by' = calculated
\t\tmode: import
\t\tsource = {("Brand", NAMEOF(CanonicalReview[source_brand]), 0),("Retailer", NAMEOF(CanonicalReview[retailer]), 1),("Product Class", NAMEOF(CanonicalReview[source_product_class]), 2)}
''')

REPORT = NAME + '.Report/definition/'
write_json(REPORT + 'version.json', {'$schema': SCHEMA + '/item/report/definition/versionMetadata/1.0.0/schema.json', 'version': '2.0.0'})
write_json(REPORT + 'report.json', {'$schema': SCHEMA + '/item/report/definition/report/3.3.0/schema.json', 'themeCollection': {}, 'settings': {'useEnhancedTooltips': True, 'defaultDrillFilterOtherVisuals': True}})
VISUAL_SCHEMA = SCHEMA + '/item/report/definition/visualContainer/2.9.0/schema.json'
PAGE_SCHEMA = SCHEMA + '/item/report/definition/page/2.1.0/schema.json'
PAGES = ['Review Performance', 'Product Comparison', 'Product Explorer', 'Customer Voice', 'Review Explorer', 'Insights & Opportunities']
page_ids = ['ReportSection' + hashlib.sha256(('unified-' + title).encode()).hexdigest()[:24] for title in PAGES]
page_dir = OUT / REPORT / 'pages'
if page_dir.exists():
    shutil.rmtree(page_dir)
write_json(REPORT + 'pages/pages.json', {'$schema': SCHEMA + '/item/report/definition/pagesMetadata/1.0.0/schema.json', 'pageOrder': page_ids, 'activePageName': page_ids[0]})

def projection(table, column, kind='Column'):
    return {'field': {kind: {'Expression': {'SourceRef': {'Entity': table}}, 'Property': column}}, 'queryRef': table + '.' + column, 'nativeQueryRef': column}

def visual(kind, roles, x, y, width, height, order):
    name = hashlib.sha256(f'{kind}{roles}{x}{y}{order}'.encode()).hexdigest()[:20]
    return {'$schema': VISUAL_SCHEMA, 'name': name, 'position': {'x': x, 'y': y, 'z': order, 'height': height, 'width': width, 'tabOrder': order}, 'visual': {'visualType': kind, 'query': {'queryState': {role: {'projections': [projection(*field) for field in fields]} for role, fields in roles.items()}}}}

def textbox(value, x, y, width, height, order):
    name = hashlib.sha256(f'{value}{x}{y}'.encode()).hexdigest()[:20]
    return {'$schema': VISUAL_SCHEMA, 'name': name, 'position': {'x': x, 'y': y, 'z': order, 'height': height, 'width': width, 'tabOrder': order}, 'visual': {'visualType': 'textbox', 'objects': {'general': [{'properties': {'paragraphs': [{'textRuns': [{'value': value, 'textStyle': {'fontFamily': 'Segoe UI', 'fontSize': '13pt', 'color': '#233047'}}]}]}}]}}}

def add(page, item):
    write_json(REPORT + f'pages/{page}/visuals/{item["name"]}/visual.json', item)

def on(title, item):
    add(page_ids[PAGES.index(title)], item)

for title, page in zip(PAGES, page_ids):
    page_json = {'$schema': PAGE_SCHEMA, 'name': page, 'displayName': title, 'displayOption': 'FitToPage', 'height': 720, 'width': 1280}
    if title == 'Review Explorer':
        drill_fields = [
            ('CanonicalReview', 'source_product_id'),
            ('CanonicalReview', 'rating'),
            ('CanonicalReview', 'retailer'),
            ('CanonicalReview', 'source_brand'),
            ('CanonicalReview', 'source_product_class'),
            ('CanonicalReview', 'source_moderation_status'),
            ('NativeDate', 'boundary_period'),
            ('NativeDate', 'month_start'),
            ('ReviewDestination', 'source_product_id'),
            ('ReviewDestination', 'destination_instance'),
            ('NetworkDate', 'date'),
        ]
        filters = []
        parameters = []
        for table, column in drill_fields:
            key = 'Filter' + hashlib.sha256((table + '.' + column).encode()).hexdigest()[:24]
            field = {'Column': {'Expression': {'SourceRef': {'Entity': table}}, 'Property': column}}
            filters.append({'name': key, 'field': field, 'type': 'Categorical', 'howCreated': 'Drillthrough'})
            parameters.append({'name': 'Param_' + key, 'boundFilter': key, 'fieldExpr': field})
        page_json['filterConfig'] = {'filters': filters}
        page_json['pageBinding'] = {'name': 'Pod', 'type': 'Drillthrough', 'parameters': parameters}
    write_json(REPORT + f'pages/{page}/page.json', page_json)
    add(page, textbox(title, 20, 15, 1200, 50, 100))
    add(page, textbox('Base native cohort: 4,450 reviews, Jan 2024–present, all statuses; current selections may reduce it. Charts use UI Posted date (submission equivalence unverified). Network: 909 separate destination observations.', 20, 70, 1240, 45, 200))
    filters = [('NativeDate', 'date', 'Native UI Posted date'), ('CanonicalReview', 'source_brand', 'Brand'), ('CanonicalReview', 'retailer', 'Native retailer'), ('CanonicalReview', 'source_product_class', 'Product class'), ('CanonicalReview', 'source_moderation_status', 'Moderation status')]
    for index, (table, column, label) in enumerate(filters):
        item = visual('slicer', {'Values': [(table, column)]}, 20 + index * 248, 125, 228, 80, 300 + index)
        mode = "'Between'" if column == 'date' else "'Dropdown'"
        item['visual']['objects'] = {'data': [{'properties': {'mode': {'expr': {'Literal': {'Value': mode}}}}}], 'header': [{'properties': {'show': {'expr': {'Literal': {'Value': 'true'}}}, 'text': {'expr': {'Literal': {'Value': "'" + label + "'"}}}}}]}
        item['visual']['syncGroup'] = {'groupName': 'KiddeUnified_' + table + '_' + column, 'fieldChanges': True, 'filterChanges': True}
        add(page, item)
    add(page, textbox('Native filters affect native metrics only. Product classes are source labels. Model/Generation need approval; native retailer has one value. Network dates are not governed analytical dates.', 20, 665, 1240, 42, 9900))

on('Review Performance', visual('cardVisual', {'Data': [('CanonicalReview', 'Average Rating', 'Measure'), ('CanonicalReview', 'Review Volume', 'Measure'), ('CanonicalReview', 'Native Retailers Represented', 'Measure')]}, 20, 220, 930, 100, 1000))
on('Review Performance', textbox('Models Represented: unavailable pending approved identity mapping', 970, 220, 290, 100, 1050))
on('Review Performance', visual('slicer', {'Values': [('MetricSelector', 'Metric')]}, 20, 325, 300, 70, 1100))
on('Review Performance', visual('lineChart', {'Category': [('NativeDate', 'month_start')], 'Series': [('Compare by', 'Compare by')], 'Y': [('CanonicalReview', 'Selected Metric Value', 'Measure')]}, 340, 325, 920, 160, 1200))
on('Review Performance', visual('cardVisual', {'Data': [('ReviewDestination', 'Network Destination Observations', 'Measure'), ('ReviewDestination', 'Network Destinations Represented', 'Measure')]}, 20, 400, 300, 80, 1250))
comparison_page1 = visual('slicer', {'Values': [('Compare by', 'Compare by')]}, 20, 490, 300, 70, 1300)
comparison_page1['visual']['syncGroup'] = {'groupName': 'KiddeUnified_CompareBy', 'fieldChanges': True, 'filterChanges': True}
on('Review Performance', comparison_page1)
on('Review Performance', visual('clusteredBarChart', {'Category': [('Compare by', 'Compare by')], 'Y': [('CanonicalReview', 'Selected Metric Value', 'Measure')]}, 340, 490, 920, 150, 1400))
on('Review Performance', textbox('Native trend and comparison. Star % = rated native reviews in the filter. Sep 1, 2024 is a descriptive reference, not causal. Select a month then use Review Explorer for evidence.', 20, 565, 300, 75, 1500))
comparison_page2 = visual('slicer', {'Values': [('Compare by', 'Compare by')]}, 20, 220, 300, 80, 1000)
comparison_page2['visual']['syncGroup'] = {'groupName': 'KiddeUnified_CompareBy', 'fieldChanges': True, 'filterChanges': True}
on('Product Comparison', comparison_page2)
on('Product Comparison', visual('clusteredBarChart', {'Category': [('Compare by', 'Compare by')], 'Y': [('CanonicalReview', 'Selected Metric Value', 'Measure')]}, 340, 220, 920, 205, 1100))
on('Product Comparison', visual('tableEx', {'Values': [('ReviewDestination', 'destination_instance'), ('ReviewDestination', 'Network Destination Observations', 'Measure'), ('ReviewDestination', 'Network Average Rating', 'Measure')]}, 340, 440, 920, 200, 1150))
on('Product Comparison', textbox('Upper chart: selected native metric by Brand, Retailer or Class. Lower table: network destination volume and average rating by retailer. Native retailer has one value; no cross-retailer ranking. Classes are source labels. Separate populations; no combined count.', 20, 330, 300, 230, 1200))
on('Product Explorer', textbox('Native source Product IDs (not approved Models/SKUs) — review volume and average rating', 20, 220, 1240, 35, 900))
on('Product Explorer', visual('tableEx', {'Values': [('CanonicalReview', 'source_product_id'), ('CanonicalReview', 'source_brand'), ('CanonicalReview', 'source_product_class'), ('CanonicalReview', 'Review Volume', 'Measure'), ('CanonicalReview', 'Average Rating', 'Measure')]}, 20, 255, 1240, 175, 1000))
on('Product Explorer', textbox('Network source Product IDs (not approved Models/SKUs) — destination observations; no approved native link', 20, 435, 1240, 35, 1100))
on('Product Explorer', visual('tableEx', {'Values': [('ReviewDestination', 'destination_instance'), ('ReviewDestination', 'source_product_id'), ('ReviewDestination', 'Network Destination Observations', 'Measure'), ('ReviewDestination', 'Network Average Rating', 'Measure')]}, 20, 475, 1240, 165, 1200))
on('Customer Voice', visual('clusteredColumnChart', {'Category': [('CanonicalReview', 'rating')], 'Y': [('CanonicalReview', 'Review Volume', 'Measure')]}, 20, 220, 1240, 170, 950))
on('Customer Voice', visual('tableEx', {'Values': [('CanonicalReview', 'external_review_id'), ('CanonicalReview', 'source_product_id'), ('CanonicalReview', 'ui_displayed_posted_date'), ('CanonicalReview', 'rating'), ('CanonicalReview', 'review_title'), ('CanonicalReview', 'review_text'), ('CanonicalReview', 'source_moderation_status')]}, 20, 405, 1240, 235, 1000))
network_date_filter = visual('slicer', {'Values': [('NetworkDate', 'date')]}, 20, 210, 290, 70, 800)
network_date_filter['visual']['syncGroup'] = {'groupName': 'KiddeUnified_NetworkDate_date', 'fieldChanges': True, 'filterChanges': True}
on('Review Explorer', network_date_filter)
network_rating_filter = visual('slicer', {'Values': [('ReviewDestination', 'rating')]}, 330, 210, 290, 70, 850)
network_rating_filter['visual']['syncGroup'] = {'groupName': 'KiddeUnified_ReviewDestination_rating', 'fieldChanges': True, 'filterChanges': True}
on('Review Explorer', network_rating_filter)
on('Review Explorer', textbox('Network filters: CSV Submission Date and rating. Native review evidence below uses UI Posted date.', 650, 215, 610, 60, 875))
on('Review Explorer', textbox('Native review evidence — source Review ID; reviewer PII omitted', 20, 285, 1240, 35, 900))
on('Review Explorer', visual('tableEx', {'Values': [('CanonicalReview', 'external_review_id'), ('CanonicalReview', 'source_product_id'), ('CanonicalReview', 'ui_displayed_posted_date'), ('CanonicalReview', 'rating'), ('CanonicalReview', 'review_title'), ('CanonicalReview', 'review_text'), ('CanonicalReview', 'source_record_sha256')]}, 20, 325, 1240, 150, 1000))
on('Review Explorer', textbox('Network destination evidence — source Review ID; no approved canonical link', 20, 480, 1240, 30, 1100))
on('Review Explorer', visual('tableEx', {'Values': [('ReviewDestination', 'external_review_id'), ('ReviewDestination', 'destination_instance'), ('ReviewDestination', 'source_product_id'), ('ReviewDestination', 'review_submission_date'), ('ReviewDestination', 'rating'), ('ReviewDestination', 'review_title'), ('ReviewDestination', 'review_text'), ('ReviewDestination', 'canonical_link_status'), ('ReviewDestination', 'evidence_lineage_json')]}, 20, 515, 1240, 125, 1200))
on('Insights & Opportunities', visual('tableEx', {'Values': [('NativeDate', 'boundary_period'), ('CanonicalReview', 'Review Volume', 'Measure'), ('CanonicalReview', 'Average Rating', 'Measure'), ('CanonicalReview', '1–2 Star %', 'Measure'), ('CanonicalReview', '4–5 Star %', 'Measure')]}, 20, 220, 1240, 120, 1000))
on('Insights & Opportunities', textbox('Pre-TruePoint: Jan 1–Aug 31, 2024. TruePoint period: Sep 1, 2024–present. Descriptive only. Star % denominator: rated native reviews in the current filter.', 20, 345, 1240, 40, 1050))
on('Insights & Opportunities', visual('tableEx', {'Values': [('Coverage', 'scope'), ('Coverage', 'observed_count'), ('Coverage', 'canonical_customer_count'), ('Coverage', 'complete'), ('Coverage', 'date_basis')]}, 20, 390, 1240, 80, 1100))
on('Insights & Opportunities', textbox('Primary native cohort: 4,450 (4,270 Approved, 179 Rejected, 1 Pending). Historical native archive: 4,470 pre-2024 reviews, excluded. Network: 909 partial, unlinked destination observations.', 20, 570, 1240, 35, 1150))
on('Insights & Opportunities', textbox('Amazon row history unavailable. Walmart: 345 retained observations, excluded; historical completeness unproven. Other retailers unverified. Connections counts are context only; network identity/date clarification is deferred.', 20, 610, 1240, 45, 1200))

on('Insights & Opportunities', textbox('Fixed full-period sensitivity (not affected by slicers): Approved-only early/later averages differ by −0.552 stars (1,317 / 2,953 reviews). UI Posted dates; descriptive, not causal. Action: inspect product mix and exact low-star evidence before choosing remediation. Keyword matches are leads, not validated complaint prevalence.', 20, 475, 1240, 90, 1125))

# Persist actual selector defaults and field-parameter bindings, not only labels.
def literal(value):
    return {'expr': {'Literal': {'Value': value}}}

def selector_state(table, column, selected):
    return {'selection': [{'properties': {'singleSelect': literal('true')}}],
            'general': [{'properties': {'filter': {'filter': {'Version': 2,
                'From': [{'Name': 's', 'Entity': table, 'Type': 0}],
                'Where': [{'Condition': {'In': {'Expressions': [{'Column': {'Expression': {'SourceRef': {'Source': 's'}}, 'Property': column}}],
                                             'Values': [[{'Literal': {'Value': "'" + selected + "'"}}]]}}}]}}}}]}

# The comparison page must have its own synchronized metric control.
metric_page2 = visual('slicer', {'Values': [('MetricSelector', 'Metric')]}, 20, 570, 300, 70, 1600)
on('Product Comparison', metric_page2)
for path in (OUT / REPORT / 'pages').rglob('visual.json'):
    item = json.loads(path.read_text()); v = item['visual']; query = v.get('query', {}); states = query.get('queryState', {})
    for role, state in states.items():
        for proj in state.get('projections', []):
            field = proj['field'].get('Column', {}); table = field.get('Expression', {}).get('SourceRef', {}).get('Entity'); column = field.get('Property')
            if v['visualType'] == 'slicer' and table in {'MetricSelector', 'Compare by'}:
                v.setdefault('objects', {}).update(selector_state(table, column, 'Average Rating' if table == 'MetricSelector' else 'Brand'))
                v['syncGroup'] = {'groupName': 'KiddeUnified_' + table, 'fieldChanges': True, 'filterChanges': True}
            elif table == 'Compare by':
                state['fieldParameters'] = [{'parameterExpr': projection('Compare by', 'Compare by')['field'], 'index': 0, 'length': 1}]
                state['projections'] = [projection('CanonicalReview', 'source_brand')]
    if v['visualType'] == 'lineChart':
        query['sortDefinition'] = {'sort': [{'field': projection('NativeDate', 'month_start')['field'], 'direction': 'Ascending'}], 'isDefaultSort': True}
    if v['visualType'] == 'slicer' and any(p.get('field', {}).get('Column', {}).get('Property') == 'date' for st in states.values() for p in st.get('projections', [])):
        # Native source/date tables contain only the primary period, so unfiltered default is Jan2024-present.
        v.setdefault('objects', {}).setdefault('data', [{'properties': {'mode': literal("'Between'")}}])
    path.write_text(json.dumps(item, ensure_ascii=False, indent=2) + '\n')

receipt = {
    'source_bundle_path': str(DATA),
    'source_bundle_manifest_sha256': sha256(DATA / 'manifest.json'),
    'source_csv_sha256': {table + '.csv': sha256(DATA / (table + '.csv')) for table in TABLES},
    'pages': PAGES,
    'visual_counts': {title: len(list((OUT / REPORT / 'pages' / page / 'visuals').glob('*/visual.json'))) for title, page in zip(PAGES, page_ids)},
    'native_customer_identity_claim': 'native_source_candidate_only',
    'network_destination_observations_separate': True,
    'runtime_render_verified': False,
}
write_json('BUILD_RECEIPT.json', receipt)
visual_inventory = []
for title, page in zip(PAGES, page_ids):
    for path in sorted((OUT / REPORT / 'pages' / page / 'visuals').glob('*/visual.json')):
        item = json.loads(path.read_text(encoding='utf-8'))
        info = item['visual']
        field_refs = []
        for role, state in info.get('query', {}).get('queryState', {}).items():
            for field in state.get('projections', []):
                for kind, value in field['field'].items():
                    field_refs.append({'role': role, 'table': value['Expression']['SourceRef']['Entity'], 'field': value['Property'], 'kind': kind})
        text = None
        if info['visualType'] == 'textbox':
            text = info['objects']['general'][0]['properties']['paragraphs'][0]['textRuns'][0]['value']
        visual_inventory.append({'page': title, 'visual_id': item['name'], 'type': info['visualType'], 'title_or_text': text, 'fields': field_refs, 'position': item['position'], 'actual_visual_inspection': False})
write_json('VISUAL_INVENTORY.json', {'source_manifest_sha256': receipt['source_bundle_manifest_sha256'], 'visual_count': len(visual_inventory), 'actual_visual_inspection': False, 'visuals': visual_inventory})
print(json.dumps({'pbip': str(OUT / (NAME + '.pbip')), 'visual_counts': receipt['visual_counts'], 'manifest_sha256': receipt['source_bundle_manifest_sha256']}, indent=2))
