"""Source-faithful native candidate integration into local V2 serving contracts."""
from __future__ import annotations
import csv,hashlib,json,sqlite3
from collections import Counter
from datetime import date,datetime,timedelta
from decimal import Decimal
from pathlib import Path
from src.intelligence.review_performance_v2 import ReviewPerformanceRow,summarize_reviews
from src.processing.bazaarvoice_staging.ui_products import load_enriched,monthly_products,compare_periods,safe_aggregate
from src.processing.bazaarvoice_staging.stage import sha256

SOURCE='bazaarvoice_native_ui'

def canonical_candidates(rows):
    result=[];seen={}
    for r in rows:
        identity=f"bazaarvoice|kidde_native|{r['review_id']}"
        digest=hashlib.sha256(identity.encode()).hexdigest()
        extra=r['product_enrichment']
        item=dict(review_key=digest,external_review_id=r['review_id'],source_name=SOURCE,destination_instance='kidde_native',
            source_product_key=f"bazaarvoice|kidde_native|{r['source_product_id']}" if r['source_product_id'] else None,
            source_product_id=r['source_product_id'],source_brand=r['source_brand'],source_product_class=r['source_category'],
            source_category_id=r['source_category_id'],retailer='Kidde native (Bazaarvoice)',model_id=None,model_number=None,generation=None,
            review_date=None,review_submitted_at=None,review_published_at=None,ui_displayed_posted_date=r['ui_displayed_posted_date'],
            ui_last_moderated_date=r['ui_last_moderated_date'],collected_at_utc=r['review_collected_at'],
            rating=r['rating'],rating_scale=5,rating_evidence_type='source_observed',review_title=r['title'],review_text=r['review_text'],
            review_url='https://portal.bazaarvoice.com'+r['review_detail_url'],source_moderation_status=r['source_moderation_status'],
            mapping_status='source_id_bound_v2_mapping_unapproved',date_status=r['analytical_date_status'],canonical_status='candidate_quarantined',
            date_basis='ui_displayed_posted_date',source_page_number=r['page_number'],source_card_ordinal=r['card_ordinal'],
            source_page_sha256=r['source_page_sha256'],source_record_sha256=r['record_sha256'],
            product_evidence_sha256=extra['product_evidence_sha256'],catalog_binding_status=extra['catalog_binding_status'],
            model_mapping_approved=0,submitted_date_verified=0)
        if type(item['rating']) is not int or item['rating'] not in range(1,6):raise ValueError('invalid discrete rating')
        date.fromisoformat(item['ui_displayed_posted_date'])
        if identity in seen:raise ValueError('duplicate or conflicting source identity; no winner selected')
        seen[identity]=item;result.append(item)
    return result

def write_csv(path,rows,fields=None):
    fields=fields or list(rows[0])
    with path.open('w',newline='',encoding='utf-8-sig') as f:
        w=csv.DictWriter(f,fieldnames=fields);w.writeheader();w.writerows(rows)

def build(ui_run,products_run,output):
    if output.exists():raise FileExistsError('immutable local integration output exists')
    rows=canonical_candidates(load_enriched(products_run,ui_run))
    oracle=[ReviewPerformanceRow(review_id=i+1,review_posted_date=None,collected_date=datetime.fromisoformat(r['collected_at_utc'].replace('Z','+00:00')).date(),retailer=r['retailer'],mapping_status=r['mapping_status'],rating=Decimal(r['rating']),rating_evidence_type='source_observed') for i,r in enumerate(rows)]
    expected=summarize_reviews(oracle);output.mkdir(parents=True)
    write_csv(output/'ReviewExplorer.csv',rows)
    products={}
    for r in rows:
        key=r['source_product_key'];values={k:r[k] for k in ('source_product_key','source_product_id','source_brand','source_product_class','source_category_id')}
        if key in products and products[key]!=values:raise ValueError('conflicting source product descriptors')
        products[key]=values
    write_csv(output/'SourceProduct.csv',list(products.values()))
    start=date(2024,1,1);end=date(2026,10,4);dates=[];day=start
    while day<end:
        dates.append(dict(date=day.isoformat(),month_start=day.replace(day=1).isoformat(),year=day.year,month=day.month,boundary_period='Before September 1, 2024' if day<date(2024,9,1) else 'September 1, 2024 onward'));day+=timedelta(days=1)
    write_csv(output/'Date.csv',dates)
    monthly=safe_aggregate(monthly_products(products_run,ui_run,start=start,end_exclusive=end))
    metrics=('average_rating','observed_review_volume','one_star_percentage','one_two_star_percentage','four_five_star_percentage','five_star_percentage')
    write_csv(output/'MonthlyTrend.csv',[dict(month=m['start'],**{k:m[k] for k in metrics},coverage=m['coverage'],date_basis='ui_displayed_posted_date') for m in monthly])
    coverage=[dict(source=SOURCE,observed_review_count=len(rows),included_in_model=True,complete=False,date_basis='UI displayed Posted; submission equivalence unverified'),dict(source='Retailer network',observed_review_count=None,included_in_model=False,complete=False,date_basis='Separate governed source; not merged'),dict(source='Amazon',observed_review_count=None,included_in_model=False,complete=False,date_basis='Unavailable in this model'),dict(source='Other sources',observed_review_count=None,included_in_model=False,complete=False,date_basis='Not included in this native-only model')]
    write_csv(output/'SourceCoverage.csv',coverage)
    db=sqlite3.connect(output/'v2_native.sqlite');columns=list(rows[0]);numeric={'rating','rating_scale','source_page_number','source_card_ordinal','model_mapping_approved','submitted_date_verified'}
    db.execute('CREATE TABLE canonical_review_candidates ('+','.join('"'+c+'" '+('INTEGER' if c in numeric else 'TEXT')+(' PRIMARY KEY' if c=='review_key' else '') for c in columns)+')')
    db.executemany('INSERT INTO canonical_review_candidates VALUES ('+','.join('?' for c in columns)+')',[[r[c] for c in columns] for r in rows])
    db.execute('CREATE UNIQUE INDEX candidate_source_identity ON canonical_review_candidates(source_name,destination_instance,external_review_id)')
    db.execute('CREATE VIEW vw_v2_review_explorer AS SELECT *, review_date AS review_posted_date FROM canonical_review_candidates')
    db.execute('CREATE VIEW vw_v2_review_performance AS SELECT *, 1 AS review_count, 1 AS rated_review_count, rating AS rating_star FROM vw_v2_review_explorer')
    db.execute('CREATE VIEW vw_v2_ui_posted_review_trend AS SELECT substr(ui_displayed_posted_date,1,7) AS month, COUNT(*) AS review_count, AVG(rating) AS average_rating FROM vw_v2_review_performance GROUP BY month')
    actual=db.execute('SELECT COUNT(*),COUNT(DISTINCT review_key),SUM(rating),COUNT(review_posted_date),COUNT(model_id) FROM vw_v2_review_performance').fetchone();db.commit();db.close()
    if actual!=(len(rows),len(rows),sum(r['rating'] for r in rows),0,0):raise ValueError('layer reconciliation failed')
    if expected['review_count']!=len(rows) or expected['average_rating']!=Decimal(sum(r['rating'] for r in rows))/len(rows):raise ValueError('existing V2 oracle mismatch')
    measures='''Review Volume = IF(COUNTROWS(ReviewExplorer)=0,BLANK(),DISTINCTCOUNT(ReviewExplorer[review_key]))
Average Rating = AVERAGE(ReviewExplorer[rating])
Rated Review Volume = COUNT(ReviewExplorer[rating])
1-Star % = DIVIDE(COALESCE(CALCULATE([Rated Review Volume],KEEPFILTERS(ReviewExplorer[rating]=1)),0),[Rated Review Volume])
1–2 Star % = DIVIDE(COALESCE(CALCULATE([Rated Review Volume],KEEPFILTERS(ReviewExplorer[rating] IN {1,2})),0),[Rated Review Volume])
4–5 Star % = DIVIDE(COALESCE(CALCULATE([Rated Review Volume],KEEPFILTERS(ReviewExplorer[rating] IN {4,5})),0),[Rated Review Volume])
5-Star % = DIVIDE(COALESCE(CALCULATE([Rated Review Volume],KEEPFILTERS(ReviewExplorer[rating]=5)),0),[Rated Review Volume])
'''
    (output/'Measures.dax').write_text(measures)
    model={'fact':'ReviewExplorer.csv','relationships':[{'from':'Date.date','to':'ReviewExplorer.ui_displayed_posted_date','cardinality':'one_to_many','filter':'single'},{'from':'SourceProduct.source_product_key','to':'ReviewExplorer.source_product_key','cardinality':'one_to_many','filter':'single'}], 'types':{'review_key':'text','external_review_id':'text','source_product_id':'text','source_product_key':'text','rating':'int64','ui_displayed_posted_date':'date','review_date':'nullable date'},'disabled_dimensions':['model_number','generation'],'date_label':'UI displayed Posted date (not verified submission date)','pages':['Review Performance','Product Comparison','Product Explorer','Customer Voice','Review Explorer','Insights & Opportunities'],'drillthrough_key':'review_key','raw_text_local_only':True}
    (output/'semantic_model.json').write_text(json.dumps(model,indent=2)+'\n')
    comparison=safe_aggregate(compare_periods(products_run,ui_run,periods=[(start,date(2024,9,1)),(date(2024,9,1),end)]))
    report={'layer_counts':{'sealed_source':len(rows),'canonical_candidates':len(rows),'local_v2_explorer':actual[0],'local_v2_performance':actual[1],'powerbi_fact':len(rows),'source_products':len(products),'canonical_production_promoted':0,'quarantined_submission_date':len(rows),'quarantined_v2_mapping':len(rows)},'rating_sum':actual[2],'average_rating':str(expected['average_rating']),'star_counts':expected['star_counts'],'moderation_counts':dict(Counter(r['source_moderation_status'] for r in rows)),'monthly_points':len(monthly),'boundary_comparison':comparison,'base_ui_manifest_sha256':sha256(ui_run/'manifest.json'),'product_manifest_sha256':sha256(products_run/'manifest.json'),'files_sha256':{p.name:sha256(p) for p in output.iterdir() if p.is_file()},'production_write_executed':False,'date_equivalence_approved':False,'all_review_evidence_preserved':True}
    (output/'manifest.json').write_text(json.dumps(report,sort_keys=True,indent=2)+'\n');return report
