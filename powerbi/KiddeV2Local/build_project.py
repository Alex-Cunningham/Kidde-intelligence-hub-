import csv, hashlib, json, pathlib, re, shutil, sys
ROOT = pathlib.Path(__file__).resolve().parents[2]
DATA = ROOT / 'data/raw/native_v2_integration/full_v3_2026-10-03'
OUT = ROOT / 'powerbi/KiddeV2Local'
NAME='KiddeV2Local'
S='https://developer.microsoft.com/json-schemas/fabric'
for p in ['ReviewExplorer.csv','SourceProduct.csv','Date.csv','SourceCoverage.csv','manifest.json']:
    assert (DATA/p).is_file(), p
OUT.mkdir(parents=True,exist_ok=True)
def put(rel, value):
    p=OUT/rel; p.parent.mkdir(parents=True,exist_ok=True)
    p.write_text(json.dumps(value,indent=2,ensure_ascii=False)+'\n',encoding='utf-8')
def raw(rel, value):
    p=OUT/rel; p.parent.mkdir(parents=True,exist_ok=True); p.write_text(value,encoding='utf-8')
put(NAME+'.pbip',{'$schema':S+'/pbip/pbipProperties/1.0.0/schema.json','version':'1.0','artifacts':[{'report':{'path':NAME+'.Report'}}],'settings':{'enableAutoRecovery':True}})
put(NAME+'.Report/definition.pbir',{'$schema':S+'/item/report/definitionProperties/2.0.0/schema.json','version':'4.0','datasetReference':{'byPath':{'path':'../'+NAME+'.SemanticModel'}}})
put(NAME+'.SemanticModel/definition.pbism',{'$schema':S+'/item/semanticModel/definitionProperties/1.0.0/schema.json','version':'4.2','settings':{'qnaEnabled':False}})
raw(NAME+'.SemanticModel/definition/database.tmdl','database KiddeV2Local\n\tcompatibilityLevel: 1702\n\tcompatibilityMode: powerBI\n\tlanguage: 1033\n')
raw(NAME+'.SemanticModel/definition/model.tmdl','model Model\n\tculture: en-US\n\tdefaultPowerBIDataSourceVersion: powerBI_V3\n\tsourceQueryCulture: en-US\n\nref table ReviewExplorer\nref table SourceProduct\nref table Date\nref table SourceCoverage\nref table MetricSelector\nref table \'Compare by\'\n')
raw(NAME+'.SemanticModel/definition/expressions.tmdl',f'expression CSVRoot = "{DATA.as_posix()}" meta [IsParameterQuery=true, Type="Text", IsParameterQueryRequired=true]\n')
raw(NAME+'.SemanticModel/definition/relationships.tmdl',"relationship 'Posted date to reviews'\n\tfromColumn: ReviewExplorer.ui_displayed_posted_date\n\ttoColumn: Date.date\n\nrelationship 'Source product to reviews'\n\tfromColumn: ReviewExplorer.source_product_key\n\ttoColumn: SourceProduct.source_product_key\n")
fields={
 'ReviewExplorer': [('review_key','string'),('external_review_id','string'),('source_name','string'),('destination_instance','string'),('source_product_key','string'),('source_product_id','string'),('source_brand','string'),('source_product_class','string'),('retailer','string'),('model_id','string'),('model_number','string'),('generation','string'),('review_date','dateTime'),('review_submitted_at','dateTime'),('review_published_at','dateTime'),('ui_displayed_posted_date','dateTime'),('rating','int64'),('review_title','string'),('review_text','string'),('review_url','string'),('source_moderation_status','string'),('mapping_status','string'),('date_status','string'),('canonical_status','string'),('date_basis','string'),('source_page_number','int64'),('source_card_ordinal','int64'),('source_page_sha256','string'),('source_record_sha256','string'),('product_evidence_sha256','string'),('catalog_binding_status','string')],
 'SourceProduct':[('source_product_key','string'),('source_product_id','string'),('source_brand','string'),('source_product_class','string'),('source_category_id','string')],
 'Date':[('date','dateTime'),('month_start','dateTime'),('year','int64'),('month','int64'),('boundary_period','string')],
 'SourceCoverage':[('source','string'),('observed_review_count','int64'),('included_in_model','string'),('complete','string'),('date_basis','string')]
}
for tab,cols in fields.items():
    header=next(csv.reader((DATA/(tab+'.csv')).open(encoding='utf-8-sig')))
    assert all(n in header for n,t in cols),(tab,set(n for n,t in cols)-set(header))
    types=[]
    for n,t in cols:
        if t=='dateTime': mt='type date'
        elif t=='int64': mt='Int64.Type'
        else: mt='type text'
        types.append('{"'+n+'", '+mt+'}')
    keep=', '.join('"'+n+'"' for n,t in cols)
    m=f'''let
    Source = Csv.Document(File.Contents(CSVRoot & "/{tab}.csv"), [Delimiter=",", Encoding=65001, QuoteStyle=QuoteStyle.Csv]),
    Headers = Table.PromoteHeaders(Source, [PromoteAllScalars=true]),
    Selected = Table.SelectColumns(Headers, {{{keep}}}),
    Normalized = Table.TransformColumns(Selected, List.Transform(Table.ColumnNames(Selected), (column) => {{column, (value) => if value = "" then null else value, type nullable text}})),
    Typed = Table.TransformColumnTypes(Normalized, {{{', '.join(types)}}}, "en-US")
in
    Typed'''
    parts=[f'table {tab}']
    if tab=='ReviewExplorer':
        measures=[('Review Volume','IF(COUNTROWS(ReviewExplorer)=0,BLANK(),DISTINCTCOUNT(ReviewExplorer[review_key]))','#,##0'),('Average Rating','AVERAGE(ReviewExplorer[rating])','0.00'),('Rated Review Volume','COUNT(ReviewExplorer[rating])','#,##0'),('1-Star %','DIVIDE(COALESCE(CALCULATE([Rated Review Volume],KEEPFILTERS(ReviewExplorer[rating]=1)),0),[Rated Review Volume])','0.0%'),('1–2 Star %','DIVIDE(COALESCE(CALCULATE([Rated Review Volume],KEEPFILTERS(ReviewExplorer[rating] IN {1,2})),0),[Rated Review Volume])','0.0%'),('4–5 Star %','DIVIDE(COALESCE(CALCULATE([Rated Review Volume],KEEPFILTERS(ReviewExplorer[rating] IN {4,5})),0),[Rated Review Volume])','0.0%'),('5-Star %','DIVIDE(COALESCE(CALCULATE([Rated Review Volume],KEEPFILTERS(ReviewExplorer[rating]=5)),0),[Rated Review Volume])','0.0%'),('Selected Metric Value','SWITCH(SELECTEDVALUE(MetricSelector[Metric],"Review Volume"),"Average Rating",[Average Rating],"Review Volume",[Review Volume],"1-Star %",[1-Star %],"1–2 Star %",[1–2 Star %],"4–5 Star %",[4–5 Star %],"5-Star %",[5-Star %],BLANK())','0.00'),('Before Sep 2024 Volume','CALCULATE([Review Volume],KEEPFILTERS(\'Date\'[date]<DATE(2024,9,1)))','#,##0'),('Sep 2024 Onward Volume','CALCULATE([Review Volume],KEEPFILTERS(\'Date\'[date]>=DATE(2024,9,1)))','#,##0')]
        for n,formula,fmt in measures:
            parts += [f"\tmeasure '{n}' = {formula}"]
            if n=='Selected Metric Value': parts += ['\t\tformatStringDefinition = IF(SELECTEDVALUE(MetricSelector[Metric]) IN {"1-Star %","1–2 Star %","4–5 Star %","5-Star %"},"0.0%",IF(SELECTEDVALUE(MetricSelector[Metric])="Average Rating","0.00","#,##0"))']
            else: parts += [f'\t\tformatString: {fmt}']
    for n,t in cols:
        parts += [f'\tcolumn {n}',f'\t\tdataType: {t}','\t\tsummarizeBy: none',f'\t\tsourceColumn: {n}']
        if n in ('review_key','external_review_id','source_product_key','source_page_sha256','source_record_sha256','product_evidence_sha256'): parts += ['\t\tisHidden']
        if n in ('date','month_start','ui_displayed_posted_date'): parts += ['\t\tformatString: yyyy-MM-dd']
    parts += [f'\tpartition {tab} = m','\t\tmode: import','\t\tsource =']
    parts += ['\t\t\t'+line for line in m.splitlines()]
    raw(NAME+f'.SemanticModel/definition/tables/{tab}.tmdl','\n'.join(parts)+'\n')
raw(NAME+'.SemanticModel/definition/tables/MetricSelector.tmdl',"""table MetricSelector

	column Metric
		dataType: string
		summarizeBy: none
		sourceColumn: [Metric]
		sortByColumn: Ordinal

	column Ordinal
		dataType: int64
		isHidden
		summarizeBy: none
		sourceColumn: [Ordinal]

	partition MetricSelector = calculated
		mode: import
		source = DATATABLE("Metric",STRING,"Ordinal",INTEGER,{{"Average Rating",0},{"Review Volume",1},{"1-Star %",2},{"1–2 Star %",3},{"4–5 Star %",4},{"5-Star %",5}})
""")
raw(NAME+'.SemanticModel/definition/tables/Compare by.tmdl',"""table 'Compare by'

	column 'Compare by Order'
		dataType: int64
		isHidden
		formatString: 0
		summarizeBy: sum
		sourceColumn: [Value3]

	column 'Compare by Fields'
		dataType: string
		isHidden
		summarizeBy: none
		sourceColumn: [Value2]
		sortByColumn: 'Compare by Order'
		extendedProperty ParameterMetadata = {"version":3,"kind":2}

	column 'Compare by'
		dataType: string
		summarizeBy: none
		sourceColumn: [Value1]
		sortByColumn: 'Compare by Order'
		relatedColumnDetails
			groupByColumn: 'Compare by Fields'

	partition 'Compare by' = calculated
		mode: import
		source = {("Brand", NAMEOF(SourceProduct[source_brand]), 0),("Retailer", NAMEOF(ReviewExplorer[retailer]), 1),("Product Class", NAMEOF(SourceProduct[source_product_class]), 2)}
""")
R=NAME+'.Report/definition/'
put(R+'version.json',{'$schema':S+'/item/report/definition/versionMetadata/1.0.0/schema.json','version':'2.0.0'})
put(R+'report.json',{'$schema':S+'/item/report/definition/report/3.3.0/schema.json','themeCollection':{},'settings':{'useEnhancedTooltips':True,'defaultDrillFilterOtherVisuals':True}})
VSC=S+'/item/report/definition/visualContainer/2.9.0/schema.json'
PSC=S+'/item/report/definition/page/2.1.0/schema.json'
PAGE_NAMES=['Review Performance','Product Comparison','Product Explorer','Customer Voice','Review Explorer','Insights & Opportunities']
page_ids=['ReportSection'+hashlib.sha256(x.encode()).hexdigest()[:24] for x in PAGE_NAMES]
page_dir = OUT / R / 'pages'
if page_dir.exists():
    shutil.rmtree(page_dir)
put(R+'pages/pages.json',{'$schema':S+'/item/report/definition/pagesMetadata/1.0.0/schema.json','pageOrder':page_ids,'activePageName':page_ids[0]})
def proj(table,name,kind='Column'):
    return {'field':{kind:{'Expression':{'SourceRef':{'Entity':table}},'Property':name}},'queryRef':table+'.'+name,'nativeQueryRef':name}
def visual(kind,roles,x,y,w,h,z):
    uid=hashlib.sha256(f'{kind}{roles}{x}{y}{z}'.encode()).hexdigest()[:20]
    return {'$schema':VSC,'name':uid,'position':{'x':x,'y':y,'z':z,'height':h,'width':w,'tabOrder':z},'visual':{'visualType':kind,'query':{'queryState':{role:{'projections':[proj(*a) for a in arr]} for role,arr in roles.items()}}}}
def textbox(value,x,y,w,h,z):
    uid=hashlib.sha256(f'{value}{x}{y}'.encode()).hexdigest()[:20]
    return {'$schema':VSC,'name':uid,'position':{'x':x,'y':y,'z':z,'height':h,'width':w,'tabOrder':z},'visual':{'visualType':'textbox','objects':{'general':[{'properties':{'paragraphs':[{'textRuns':[{'value':value,'textStyle':{'fontFamily':'Segoe UI','fontSize':'13pt','color':'#233047'}}]}]}}]}}}
def add(page,v):
    put(R+f'pages/{page}/visuals/{v["name"]}/visual.json',v)
for i,(title,pid) in enumerate(zip(PAGE_NAMES,page_ids)):
    pg={'$schema':PSC,'name':pid,'displayName':title,'displayOption':'FitToPage','height':720,'width':1280}
    if title=='Review Explorer':
        key='Filter'+hashlib.sha256(b'product-drillthrough').hexdigest()[:24]
        field={'Column':{'Expression':{'SourceRef':{'Entity':'SourceProduct'}},'Property':'source_product_id'}}
        pg['filterConfig']={'filters':[{'name':key,'field':field,'type':'Categorical','howCreated':'Drillthrough'}]}
        pg['pageBinding']={'name':'Pod','type':'Drillthrough','parameters':[{'name':'Param_'+key,'boundFilter':key,'fieldExpr':field}]}
    put(R+f'pages/{pid}/page.json',pg)
    add(pid,textbox(title,20,15,800,55,100))
    add(pid,textbox('LOCAL CANDIDATE • 4,450 native Bazaarvoice observations • UI displayed Posted date, not verified submission date • all moderation statuses',20,70,1240,50,200))
    # Repeated page slicers provide page-level interaction without implying model/generation support.
    filters=[('Date','date'),('SourceProduct','source_brand'),('ReviewExplorer','retailer'),('SourceProduct','source_product_class')]
    for j,(tab,col) in enumerate(filters):
        v=visual('slicer',{'Values':[(tab,col)]},20+j*310,125,290,80,300+j)
        v['visual']['objects']={'data':[{'properties':{'mode':{'expr':{'Literal':{'Value':"'Between'" if col=='date' else "'Dropdown'"}}}}}], 'header':[{'properties':{'show':{'expr':{'Literal':{'Value':'true'}}},'text':{'expr':{'Literal':{'Value':"'UI Posted date'" if col=='date' else "'"+{'source_brand':'Brand','retailer':'Retailer','source_product_class':'Product Class'}[col]+"'"}}}}}]}
        v['visual']['syncGroup']={'groupName':'KiddeV2_'+tab+'_'+col,'fieldChanges':True,'filterChanges':True}
        add(pid,v)
    add(pid,textbox('Generation and Model: unavailable until governed identity mapping. The date slicer reflects the UI Posted label only.',20,665,1240,42,9900))
# Page-specific visuals
def page(n): return page_ids[PAGE_NAMES.index(n)]
def addv(n,v): add(page(n),v)
addv('Review Performance',visual('cardVisual',{'Data':[('ReviewExplorer','Review Volume','Measure'),('ReviewExplorer','Average Rating','Measure'),('ReviewExplorer','1–2 Star %','Measure')]},20,220,1240,115,1000))
addv('Review Performance',visual('slicer',{'Values':[('MetricSelector','Metric')]},20,350,300,80,1100))
addv('Review Performance',visual('lineChart',{'Category':[('Date','month_start')],'Y':[('ReviewExplorer','Selected Metric Value','Measure')]},340,350,920,290,1200))
addv('Review Performance',visual('clusteredColumnChart',{'Category':[('ReviewExplorer','rating')],'Y':[('ReviewExplorer','Review Volume','Measure')]},20,440,300,200,1250))
addv('Product Comparison',visual('slicer',{'Values':[('Compare by','Compare by')]},20,220,300,80,1000))
addv('Product Comparison',visual('clusteredBarChart',{'Category':[('Compare by','Compare by')],'Y':[('ReviewExplorer','Review Volume','Measure')]},340,220,920,420,1100))
addv('Product Comparison',textbox('Comparison choices: Brand, Retailer, Product Class. Product IDs are source-bound; canonical model mapping is pending.',20,520,300,120,1200))
addv('Product Explorer',visual('tableEx',{'Values':[('SourceProduct','source_product_id'),('SourceProduct','source_brand'),('SourceProduct','source_product_class'),('ReviewExplorer','Review Volume','Measure'),('ReviewExplorer','Average Rating','Measure')]},20,220,1240,420,1000))
addv('Customer Voice',visual('tableEx',{'Values':[('ReviewExplorer','review_key'),('ReviewExplorer','ui_displayed_posted_date'),('ReviewExplorer','rating'),('ReviewExplorer','review_title'),('ReviewExplorer','review_text'),('ReviewExplorer','source_moderation_status')]},20,220,1240,420,1000))
addv('Review Explorer',visual('tableEx',{'Values':[('ReviewExplorer','review_key'),('ReviewExplorer','source_product_id'),('ReviewExplorer','ui_displayed_posted_date'),('ReviewExplorer','rating'),('ReviewExplorer','source_moderation_status'),('ReviewExplorer','review_title'),('ReviewExplorer','review_text'),('ReviewExplorer','source_page_sha256'),('ReviewExplorer','source_record_sha256')]},20,220,1240,420,1000))
addv('Insights & Opportunities',visual('cardVisual',{'Data':[('ReviewExplorer','Before Sep 2024 Volume','Measure'),('ReviewExplorer','Sep 2024 Onward Volume','Measure')]},20,220,1240,100,1000))
addv('Insights & Opportunities',visual('tableEx',{'Values':[('Date','boundary_period'),('ReviewExplorer','Review Volume','Measure'),('ReviewExplorer','Average Rating','Measure')]},20,340,610,260,1100))
addv('Insights & Opportunities',visual('tableEx',{'Values':[('SourceCoverage','source'),('SourceCoverage','observed_review_count'),('SourceCoverage','included_in_model'),('SourceCoverage','complete'),('SourceCoverage','date_basis')]},650,340,610,260,1200))
addv('Insights & Opportunities',textbox('Sep 1, 2024 is a descriptive split, not evidence of TruePoint causation. Outside this native model, the separate network companion contains 909 observations; they are excluded from the 4,450.',20,610,1240,48,1300))
# Audit receipt, no raw records.
sha=lambda p: hashlib.sha256(p.read_bytes()).hexdigest()
receipt={'source_bundle_manifest_sha256':sha(DATA/'manifest.json'),'source_bundle_path':str(DATA),'pbip':str(OUT/(NAME+'.pbip')),'page_names':PAGE_NAMES,'visual_counts':{},'source_csv_sha256':{p:sha(DATA/p) for p in ['ReviewExplorer.csv','SourceProduct.csv','Date.csv','SourceCoverage.csv']},'runtime_render_verified':False}
for name,pid in zip(PAGE_NAMES,page_ids): receipt['visual_counts'][name]=len(list((OUT/R/'pages'/pid/'visuals').glob('*/visual.json')))
put('BUILD_RECEIPT.json',receipt)
print(json.dumps({'pbip':receipt['pbip'],'pages':len(PAGE_NAMES),'visual_counts':receipt['visual_counts'],'manifest_sha256':receipt['source_bundle_manifest_sha256']},indent=2))
