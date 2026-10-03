import csv
import json
import tempfile
import sqlite3
from unittest.mock import patch
import unittest
from datetime import date
from pathlib import Path
from src.processing.bazaarvoice_staging.stage import stage, sha256
from src.intelligence.bazaarvoice_local_serving import build_database, summarize, monthly_trends, engagement_boundary, drillthrough, source_destination_summaries, validate_aggregates

class LocalServingTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.db = self.root/'local.sqlite'
        self.catalog = self.root/'catalog.csv'
        self.catalog.write_text('Product ID\np\n')
    def tearDown(self):
        self.temp.cleanup()
    def run_stage(self, name, entries, network=False, moderated="2026-10-01"):
        rows=[]
        for rid,rating,submitted in entries:
            row={'Review ID':rid,'Overall Rating':rating,'Product ID':'p','Review Submission Date':submitted,
                 'Review First Moderated Date':moderated,'Review Text':'Synthetic private test text'}
            if network: row['Network Destination (Destination Instance)']='dest'
            rows.append(row)
        source=self.root/f'{name}.csv'
        with source.open('w',newline='') as f:
            writer=csv.DictWriter(f,fieldnames=list(rows[0]));writer.writeheader();writer.writerows(rows)
        stage(native_paths=[] if network else [source],network_paths=[source] if network else [],catalog_path=self.catalog,output_root=self.root/'runs',run_id=name)
        return self.root/'runs'/name
    def total(self, **kwargs):
        return summarize(self.db,start=date(2024,1,1),end_exclusive=date(2027,1,1),**kwargs)
    def test_rating_math_dates_lineage_and_null_dates(self):
        run=self.run_stage('a',[('r1','1','2026-08-01'),('r2','4','2026-08-02'),('r3','4','2026-08-03')])
        build_database([run],self.db)
        summary=self.total()
        self.assertEqual(summary['average_rating'],'3')
        self.assertEqual(sum(summary['star_counts'].values()),3)
        self.assertEqual(summary['observed_rated_volume'],3)
        detail=drillthrough(self.db,summary['review_keys'][0])
        self.assertEqual(detail['evidence'][0]['raw_review']['Review Text'],'Synthetic private test text')
        self.assertIsNone(detail['review']['collected_date'])
        self.assertIsNone(detail['review']['published_date'])
        self.assertIsNone(detail['review']['reported_date'])
        oct_summary=summarize(self.db,start=date(2026,10,1),end_exclusive=date(2026,11,1))
        self.assertIsNone(oct_summary['observed_review_volume'])
    def test_exact_repeats_collapse_but_lineage_retained(self):
        a=self.run_stage('a',[('r','5','2026-08-01')])
        b=self.run_stage('b',[('r','5','2026-08-01')])
        result=build_database([a,b],self.db)
        self.assertEqual(result['duplicate_observations_collapsed'],1)
        summary=self.total();self.assertEqual(summary['observed_review_volume'],1)
        self.assertEqual(len(drillthrough(self.db,summary['review_keys'][0])['evidence']),2)
    def test_conflicts_including_stage_quarantine_have_no_winner(self):
        a=self.run_stage('a',[('r','5','2026-08-01'),('r','1','2026-08-01')])
        result=build_database([a],self.db)
        self.assertEqual(result['served_identities'],0)
        self.assertEqual(result['excluded_observations'],2)
        self.assertEqual(result['conflicting_identities'],1)
        self.assertIsNone(self.total()['average_rating'])
    def test_cross_boundary_conflict_excludes_both(self):
        a=self.run_stage('a',[('r','5','2023-01-01')])
        b=self.run_stage('b',[('r','5','2026-08-01')])
        result=build_database([a,b],self.db)
        self.assertEqual(result['served_identities'],0)
        self.assertEqual(result['conflicting_identities'],1)
    def test_source_grain_filters_and_unsupported_dimensions(self):
        a=self.run_stage('a',[('r','1','2026-08-01')])
        b=self.run_stage('b',[('r','5','2026-08-01')],network=True)
        build_database([a,b],self.db)
        self.assertEqual(self.total()['observed_review_volume'],2)
        self.assertEqual(self.total(filters={'source_kind':'network'})['average_rating'],'5')
        with self.assertRaises(ValueError):self.total(filters={'model':'p'})
        with self.assertRaises(ValueError):self.total(filters={'source_product_id':'p'})
        with self.assertRaises(ValueError):self.total(filters={'source_kind':'network','source_product_id':'p'})
        self.assertEqual(self.total(filters={'source_kind':'network','destination_instance':'dest','source_product_id':'p'})['observed_review_volume'],1)
        self.assertIsNone(self.total(filters={'destination_instance':'absent'})['observed_review_volume'])
    def test_partial_month_and_boundary_no_causality(self):
        a=self.run_stage('a',[('r1','1','2024-08-31'),('r2','5','2024-09-01')])
        build_database([a],self.db)
        trends=monthly_trends(self.db,start=date(2024,8,31),end_exclusive=date(2024,10,2))
        self.assertEqual([r['observed_review_volume'] for r in trends],[1,1,None])
        split=engagement_boundary(self.db,start=date(2024,1,1),end_exclusive=date(2025,1,1))
        self.assertEqual(split['before']['average_rating'],'1')
        self.assertEqual(split['after']['average_rating'],'5')
        self.assertEqual(split['interpretation'],'descriptive_only_no_causality')
    def test_tamper_rejected_at_build_and_drillthrough(self):
        run=self.run_stage('a',[('r','5','2026-08-01')])
        build_database([run],self.db)
        key=self.total()['review_keys'][0]
        raw=next((run/'raw').glob('*native*'));raw.chmod(0o644);raw.write_text('tamper')
        with self.assertRaises(ValueError):drillthrough(self.db,key)
        with self.assertRaises(ValueError):build_database([run],self.root/'other.sqlite')
    def test_local_database_tampering_rejected(self):
        run=self.run_stage('a',[('r','5','2026-08-01')])
        build_database([run],self.db)
        with sqlite3.connect(self.db) as con:
            con.execute("UPDATE reviews SET rating='1'")
        with self.assertRaises(ValueError): self.total()

    def test_aggregate_acceptance_and_incorrect_partition_rejected(self):
        a=self.run_stage('a',[('r','1','2026-08-01')])
        b=self.run_stage('b',[('r','5','2026-09-01')],network=True)
        build_database([a,b],self.db)
        period=dict(start=date(2024,1,1),end_exclusive=date(2027,1,1))
        total=summarize(self.db,**period)
        months=monthly_trends(self.db,**period)
        sources={kind:summarize(self.db,**period,filters={'source_kind':kind}) for kind in ('native','network')}
        destinations=source_destination_summaries(self.db,**period)
        self.assertTrue(all(validate_aggregates(total,months,sources,destinations)['checks'].values()))
        self.assertEqual(len(destinations),2)
        with self.assertRaises(ValueError):validate_aggregates(total,months,sources,[])

    def test_legacy_fractional_accepted_run_and_database_fail_closed(self):
        # Simulate a legitimately sealed run created by the old permissive stage.
        run=self.run_stage('a',[('r','4.5','2026-08-01')])
        staged=run/'staged.jsonl'; quarantined=run/'quarantine.jsonl'; manifest_path=run/'manifest.json'
        record=json.loads(quarantined.read_text().strip());record['quarantine_reasons']=[]
        for p in (staged,quarantined,manifest_path,run/'manifest.sha256'):p.chmod(0o644)
        staged.write_text(json.dumps(record)+'\n');quarantined.write_text('')
        manifest=json.loads(manifest_path.read_text());manifest['staged_rows']=1;manifest['quarantined_rows']=0;manifest['quarantine_reason_counts']={}
        for name in ('staged.jsonl','quarantine.jsonl'):manifest['outputs_sha256'][name]=sha256(run/name)
        manifest_path.write_text(json.dumps(manifest));(run/'manifest.sha256').write_text(sha256(manifest_path)+'\n')
        with self.assertRaises(ValueError):build_database([run],self.db)
        valid=self.run_stage('b',[('other','5','2026-08-01')]);build_database([valid],self.db)
        with sqlite3.connect(self.db) as con:con.execute("UPDATE reviews SET rating='4.5'")
        self.db.with_suffix('.sqlite.sha256').write_text(sha256(self.db)+'\n')
        with self.assertRaises(ValueError):self.total()

    def test_legacy_invalid_timestamp_accepted_run_fails_closed(self):
        for field in ('submission','moderation'):
            with self.subTest(field=field), patch('src.processing.bazaarvoice_staging.stage.observed_date', side_effect=lambda raw: raw[:10] if raw else None):
                run=self.run_stage(field,[('r','5','2026-08-01Tbanana' if field=='submission' else '2026-08-01')], moderated='2026-08-01 99:99:99' if field=='moderation' else '2026-10-01')
            with self.assertRaises(ValueError):build_database([run],self.root/(field+'.sqlite'))

    def test_sidecar_binding_and_immutable_output(self):
        run=self.run_stage('a',[('r','5','2026-08-01')])
        manifest=json.loads((run/'manifest.json').read_text())
        sidecar=self.root/'sidecar.json'
        value={'artifact_role':'offline_acquisition_provenance_sidecar','run_id':'a','run_manifest_sha256':sha256(run/'manifest.json'),'source_file':{'sha256':manifest['raw_evidence'][1]['sha256']},'offline_staged_at_utc':'2026-10-03T00:00:00Z','original_downloaded_at':'UNKNOWN','report_filter_date_basis':'Review Submission Date','report_filter_date_basis_evidence':'Synthetic delivery metadata','report_created_at_utc':'2026-10-03T05:04:00Z'}
        sidecar.write_text(json.dumps(value))
        metadata=build_database([run],self.db,acquisition_sidecars=[sidecar])
        self.assertEqual(metadata['sources'][0]['acquisition']['original_downloaded_at'],'UNKNOWN')
        self.assertEqual(metadata['sources'][0]['acquisition']['report_filter_date_basis'],'Review Submission Date')
        self.assertEqual(metadata['sources'][0]['acquisition']['report_created_at_utc'],'2026-10-03T05:04:00Z')
        self.assertIsNone(drillthrough(self.db,self.total()['review_keys'][0])['review']['reported_date'])
        with self.assertRaises(FileExistsError):build_database([run],self.db)
        value['run_manifest_sha256']='bad';sidecar.write_text(json.dumps(value))
        with self.assertRaises(ValueError):build_database([run],self.root/'other.sqlite',acquisition_sidecars=[sidecar])

if __name__=='__main__':unittest.main()
