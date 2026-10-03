import csv,hashlib,json,pathlib,shutil
ROOT=pathlib.Path(__file__).resolve().parents[2]
DATA=ROOT/'data/raw/network_v2_integration/full_v3_2026-10-03'
OUT=ROOT/'powerbi/KiddeNetworkEvidenceLocal';NAME='KiddeNetworkEvidenceLocal'
S='https://developer.microsoft.com/json-schemas/fabric'
assert (DATA/'manifest.json').is_file()
OUT.mkdir(parents=True,exist_ok=True)
def put(rel,val):
 p=OUT/rel;p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(val,indent=2,ensure_ascii=False)+'\n',encoding='utf-8')
def raw(rel,val):
 p=OUT/rel;p.parent.mkdir(parents=True,exist_ok=True);p.write_text(val,encoding='utf-8')
put(NAME+'.pbip',{'$schema':S+'/pbip/pbipProperties/1.0.0/schema.json','version':'1.0','artifacts':[{'report':{'path':NAME+'.Report'}}],'settings':{'enableAutoRecovery':True}})
put(NAME+'.Report/definition.pbir',{'$schema':S+'/item/report/definitionProperties/2.0.0/schema.json','version':'4.0','datasetReference':{'byPath':{'path':'../'+NAME+'.SemanticModel'}}})
put(NAME+'.SemanticModel/definition.pbism',{'$schema':S+'/item/semanticModel/definitionProperties/1.0.0/schema.json','version':'4.2','settings':{'qnaEnabled':False}})
raw(NAME+'.SemanticModel/definition/database.tmdl','database KiddeNetworkEvidenceLocal\n\tcompatibilityLevel: 1702\n\tcompatibilityMode: powerBI\n\tlanguage: 1033\n')
raw(NAME+'.SemanticModel/definition/model.tmdl',"model Model\n\tculture: en-US\n\tdefaultPowerBIDataSourceVersion: powerBI_V3\n\tsourceQueryCulture: en-US\n\nref table NetworkReviewExplorer\nref table NetworkDate\nref table NetworkCoverage\nref table NetworkMetricSelector\n")
raw(NAME+'.SemanticModel/definition/expressions.tmdl',f'expression CSVRoot = "{DATA.as_posix()}" meta [IsParameterQuery=true, Type="Text", IsParameterQueryRequired=true]\n')
raw(NAME+'.SemanticModel/definition/relationships.tmdl','relationship \'CSV submission date to network reviews\'\n\tfromColumn: NetworkReviewExplorer.review_submission_date\n\ttoColumn: NetworkDate.date\n')
fields={
 'NetworkReviewExplorer':[('review_key','string'),('external_review_id','string'),('source_kind','string'),('destination_instance','string'),('source_product_key','string'),('source_product_id','string'),('source_product_name','string'),('review_submission_date','dateTime'),('review_submission_raw','string'),('review_first_moderated_date','dateTime'),('review_published_at','dateTime'),('rating','int64'),('review_title','string'),('review_text','string'),('source_brand','string'),('model_id','string'),('generation','string'),('mapping_status','string'),('date_basis','string'),('unique_syndicated_original_proven','string'),('evidence_lineage_json','string')],
 'NetworkDate':[('date','dateTime'),('month_start','dateTime')],
 'NetworkCoverage':[('source','string'),('observed_source_destination_identities','int64'),('complete','string'),('date_basis','string'),('native_fact_combined','string'),('syndicated_originals_deduplicated','string')]
}
for tab,cols in fields.items():
 with (DATA/(tab+'.csv')).open(encoding='utf-8-sig',newline='') as f: header=next(csv.reader(f))
 assert all(n in header for n,t in cols),(tab,[n for n,t in cols if n not in header])
 typs=[]
 for n,t in cols:
  mt='type date' if t=='dateTime' else ('Int64.Type' if t=='int64' else 'type text')
  typs.append('{"'+n+'", '+mt+'}')
 keep=', '.join('"'+n+'"' for n,t in cols)
 m=f'''let
    Source = Csv.Document(File.Contents(CSVRoot & "/{tab}.csv"), [Delimiter=",", Encoding=65001, QuoteStyle=QuoteStyle.Csv]),
    Headers = Table.PromoteHeaders(Source, [PromoteAllScalars=true]),
    Selected = Table.SelectColumns(Headers, {{{keep}}}),
    Normalized = Table.TransformColumns(Selected, List.Transform(Table.ColumnNames(Selected), (column) => {{column, (value) => if value = "" then null else value, type nullable text}})),
    Typed = Table.TransformColumnTypes(Normalized, {{{', '.join(typs)}}}, "en-US")
in
    Typed'''
 lines=[f'table {tab}']
 if tab=='NetworkReviewExplorer':
  measures=[('Network Review Volume','IF(COUNTROWS(NetworkReviewExplorer)=0,BLANK(),DISTINCTCOUNT(NetworkReviewExplorer[review_key]))','#,##0'),('Network Average Rating','AVERAGE(NetworkReviewExplorer[rating])','0.00'),('Network Rated Review Volume','COUNT(NetworkReviewExplorer[rating])','#,##0'),('Network 1-Star %','DIVIDE(COALESCE(CALCULATE([Network Rated Review Volume],KEEPFILTERS(NetworkReviewExplorer[rating]=1)),0),[Network Rated Review Volume])','0.0%'),('Network 1–2 Star %','DIVIDE(COALESCE(CALCULATE([Network Rated Review Volume],KEEPFILTERS(NetworkReviewExplorer[rating] IN {1,2})),0),[Network Rated Review Volume])','0.0%'),('Network 4–5 Star %','DIVIDE(COALESCE(CALCULATE([Network Rated Review Volume],KEEPFILTERS(NetworkReviewExplorer[rating] IN {4,5})),0),[Network Rated Review Volume])','0.0%'),('Network 5-Star %','DIVIDE(COALESCE(CALCULATE([Network Rated Review Volume],KEEPFILTERS(NetworkReviewExplorer[rating]=5)),0),[Network Rated Review Volume])','0.0%'),('Network Selected Metric Value','SWITCH(SELECTEDVALUE(NetworkMetricSelector[Metric],"Review Volume"),"Average Rating",[Network Average Rating],"Review Volume",[Network Review Volume],"1-Star %",[Network 1-Star %],"1–2 Star %",[Network 1–2 Star %],"4–5 Star %",[Network 4–5 Star %],"5-Star %",[Network 5-Star %],BLANK())','0.00')]
  for n,dax,fmt in measures:
   lines.append(f"\tmeasure '{n}' = {dax}")
   if n=='Network Selected Metric Value':lines.append('\t\tformatStringDefinition = IF(SELECTEDVALUE(NetworkMetricSelector[Metric]) IN {"1-Star %","1–2 Star %","4–5 Star %","5-Star %"},"0.0%",IF(SELECTEDVALUE(NetworkMetricSelector[Metric])="Average Rating","0.00","#,##0"))')
   else:lines.append(f'\t\tformatString: {fmt}')
 for n,t in cols:
  lines += [f'\tcolumn {n}',f'\t\tdataType: {t}','\t\tsummarizeBy: none',f'\t\tsourceColumn: {n}']
  if n in ('review_key','external_review_id','source_product_key'):lines.append('\t\tisHidden')
  if t=='dateTime':lines.append('\t\tformatString: yyyy-MM-dd')
 lines += [f'\tpartition {tab} = m','\t\tmode: import','\t\tsource =']+['\t\t\t'+x for x in m.splitlines()]
 raw(NAME+f'.SemanticModel/definition/tables/{tab}.tmdl','\n'.join(lines)+'\n')
raw(NAME+'.SemanticModel/definition/tables/NetworkMetricSelector.tmdl',"""table NetworkMetricSelector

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

	partition NetworkMetricSelector = calculated
		mode: import
		source = DATATABLE("Metric",STRING,"Ordinal",INTEGER,{{"Average Rating",0},{"Review Volume",1},{"1-Star %",2},{"1–2 Star %",3},{"4–5 Star %",4},{"5-Star %",5}})
""")
R=NAME+'.Report/definition/'
put(R+'version.json',{'$schema':S+'/item/report/definition/versionMetadata/1.0.0/schema.json','version':'2.0.0'})
put(R+'report.json',{'$schema':S+'/item/report/definition/report/3.3.0/schema.json','themeCollection':{},'settings':{'useEnhancedTooltips':True,'defaultDrillFilterOtherVisuals':True}})
VSC=S+'/item/report/definition/visualContainer/2.9.0/schema.json';PSC=S+'/item/report/definition/page/2.1.0/schema.json'
NAMES=['Review Performance','Product Comparison','Product Explorer','Customer Voice','Review Explorer','Insights & Opportunities']
PIDS=['ReportSection'+hashlib.sha256(('network-'+n).encode()).hexdigest()[:24] for n in NAMES]
page_dir=OUT/R/'pages'
if page_dir.exists():shutil.rmtree(page_dir)
put(R+'pages/pages.json',{'$schema':S+'/item/report/definition/pagesMetadata/1.0.0/schema.json','pageOrder':PIDS,'activePageName':PIDS[0]})
def projection(tab,col,kind='Column'):
 return {'field':{kind:{'Expression':{'SourceRef':{'Entity':tab}},'Property':col}},'queryRef':tab+'.'+col,'nativeQueryRef':col}
def vis(kind,roles,x,y,w,h,z):
 name=hashlib.sha256(f'{kind}{roles}{x}{y}{z}'.encode()).hexdigest()[:20]
 return {'$schema':VSC,'name':name,'position':{'x':x,'y':y,'z':z,'height':h,'width':w,'tabOrder':z},'visual':{'visualType':kind,'query':{'queryState':{role:{'projections':[projection(*p) for p in values]} for role,values in roles.items()}}}}
def textvis(value,x,y,w,h,z):
 name=hashlib.sha256(f'{value}{x}{y}'.encode()).hexdigest()[:20]
 return {'$schema':VSC,'name':name,'position':{'x':x,'y':y,'z':z,'height':h,'width':w,'tabOrder':z},'visual':{'visualType':'textbox','objects':{'general':[{'properties':{'paragraphs':[{'textRuns':[{'value':value,'textStyle':{'fontFamily':'Segoe UI','fontSize':'13pt','color':'#233047'}}]}]}}]}}}
def add(pid,v):put(R+f'pages/{pid}/visuals/{v["name"]}/visual.json',v)
for title,pid in zip(NAMES,PIDS):
 pg={'$schema':PSC,'name':pid,'displayName':title,'displayOption':'FitToPage','height':720,'width':1280}
 if title=='Review Explorer':
  key='Filter'+hashlib.sha256(b'network-product-drillthrough').hexdigest()[:24]
  field={'Column':{'Expression':{'SourceRef':{'Entity':'NetworkReviewExplorer'}},'Property':'source_product_key'}}
  pg['filterConfig']={'filters':[{'name':key,'field':field,'type':'Categorical','howCreated':'Drillthrough'}]}
  pg['pageBinding']={'name':'Pod','type':'Drillthrough','parameters':[{'name':'Param_'+key,'boundFilter':key,'fieldExpr':field}]}
 put(R+f'pages/{pid}/page.json',pg)
 add(pid,textvis(title+' — NETWORK ONLY',20,15,1100,55,100))
 add(pid,textvis('909 exported network observations • CSV Review Submission Date • Jul 21–Sep 27, 2026 observed • moderation eligibility unknown • no native union or syndication dedupe',20,70,1240,50,200))
 filters=[('NetworkDate','date','CSV submission date'),('NetworkReviewExplorer','destination_instance','Retailer destination'),('NetworkReviewExplorer','source_product_id','Source Product ID'),('NetworkReviewExplorer','rating','Rating')]
 for j,(tab,col,label) in enumerate(filters):
  v=vis('slicer',{'Values':[(tab,col)]},20+j*310,125,290,80,300+j)
  mode="'Between'" if col=='date' else "'Dropdown'"
  v['visual']['objects']={'data':[{'properties':{'mode':{'expr':{'Literal':{'Value':mode}}}}}],'header':[{'properties':{'show':{'expr':{'Literal':{'Value':'true'}}},'text':{'expr':{'Literal':{'Value':"'"+label+"'"}}}}}]}
  v['visual']['syncGroup']={'groupName':'KiddeNetwork_'+tab+'_'+col,'fieldChanges':True,'filterChanges':True}
  add(pid,v)
 add(pid,textvis('Brand, canonical Model, and Generation unavailable. Source product ID is retailer-scoped evidence, not an approved model mapping.',20,665,1240,42,9900))
page=lambda title:PIDS[NAMES.index(title)]
def av(title,v):add(page(title),v)
av('Review Performance',vis('cardVisual',{'Data':[('NetworkReviewExplorer','Network Review Volume','Measure'),('NetworkReviewExplorer','Network Average Rating','Measure'),('NetworkReviewExplorer','Network 1–2 Star %','Measure')]},20,220,1240,110,1000))
av('Review Performance',vis('slicer',{'Values':[('NetworkMetricSelector','Metric')]},20,345,300,80,1100))
av('Review Performance',vis('lineChart',{'Category':[('NetworkDate','month_start')],'Y':[('NetworkReviewExplorer','Network Selected Metric Value','Measure')]},340,345,920,295,1200))
av('Review Performance',vis('clusteredColumnChart',{'Category':[('NetworkReviewExplorer','rating')],'Y':[('NetworkReviewExplorer','Network Review Volume','Measure')]},20,440,300,200,1250))
av('Product Comparison',vis('clusteredBarChart',{'Category':[('NetworkReviewExplorer','destination_instance')],'Y':[('NetworkReviewExplorer','Network Review Volume','Measure')]},20,220,610,410,1000))
av('Product Comparison',vis('tableEx',{'Values':[('NetworkReviewExplorer','destination_instance'),('NetworkReviewExplorer','source_product_id'),('NetworkReviewExplorer','source_product_name'),('NetworkReviewExplorer','Network Review Volume','Measure'),('NetworkReviewExplorer','Network Average Rating','Measure')]},650,220,610,410,1100))
av('Product Explorer',vis('tableEx',{'Values':[('NetworkReviewExplorer','source_product_key'),('NetworkReviewExplorer','destination_instance'),('NetworkReviewExplorer','source_product_id'),('NetworkReviewExplorer','source_product_name'),('NetworkReviewExplorer','Network Review Volume','Measure'),('NetworkReviewExplorer','Network Average Rating','Measure')]},20,220,1240,420,1000))
av('Customer Voice',vis('tableEx',{'Values':[('NetworkReviewExplorer','review_key'),('NetworkReviewExplorer','review_submission_date'),('NetworkReviewExplorer','rating'),('NetworkReviewExplorer','review_title'),('NetworkReviewExplorer','review_text'),('NetworkReviewExplorer','destination_instance')]},20,220,1240,420,1000))
av('Review Explorer',vis('tableEx',{'Values':[('NetworkReviewExplorer','review_key'),('NetworkReviewExplorer','destination_instance'),('NetworkReviewExplorer','source_product_id'),('NetworkReviewExplorer','review_submission_date'),('NetworkReviewExplorer','rating'),('NetworkReviewExplorer','review_title'),('NetworkReviewExplorer','review_text'),('NetworkReviewExplorer','evidence_lineage_json')]},20,220,1240,420,1000))
av('Insights & Opportunities',vis('cardVisual',{'Data':[('NetworkReviewExplorer','Network Review Volume','Measure'),('NetworkReviewExplorer','Network Average Rating','Measure')]},20,220,1240,100,1000))
av('Insights & Opportunities',vis('clusteredColumnChart',{'Category':[('NetworkDate','month_start')],'Y':[('NetworkReviewExplorer','Network Review Volume','Measure')]},20,340,610,260,1100))
av('Insights & Opportunities',vis('tableEx',{'Values':[('NetworkCoverage','source'),('NetworkCoverage','observed_source_destination_identities'),('NetworkCoverage','complete'),('NetworkCoverage','date_basis'),('NetworkCoverage','native_fact_combined'),('NetworkCoverage','syndicated_originals_deduplicated')]},650,340,610,260,1200))
av('Insights & Opportunities',textvis('Only Jul–Sep 2026 network observations are available here. Jan 2024–present coverage and a Sep 2024 comparison are unavailable. Seven new reports used Content publish-date filtering; the prior September filter basis is unverified. CSV submission date is the chart axis. Moderation eligibility was not provided.',20,610,1240,50,1300))
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
receipt={'source_bundle_manifest_sha256':sha(DATA/'manifest.json'),'source_bundle_path':str(DATA),'pbip':str(OUT/(NAME+'.pbip')),'page_names':NAMES,'visual_counts':{n:len(list((OUT/R/'pages'/pid/'visuals').glob('*/visual.json'))) for n,pid in zip(NAMES,PIDS)},'source_csv_sha256':{n:sha(DATA/n) for n in ['NetworkReviewExplorer.csv','NetworkDate.csv','NetworkCoverage.csv']},'native_fact_combined':False,'syndication_deduped':False,'runtime_render_verified':False}
put('BUILD_RECEIPT.json',receipt)
print(json.dumps({'pbip':receipt['pbip'],'pages':len(NAMES),'visual_counts':receipt['visual_counts'],'source_bundle_manifest_sha256':receipt['source_bundle_manifest_sha256']},indent=2))
