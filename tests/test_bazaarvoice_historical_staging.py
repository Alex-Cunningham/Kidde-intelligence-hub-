import csv
from src.processing.bazaarvoice_staging.stage import observed_date
import json
import tempfile
import unittest
from pathlib import Path

from src.processing.bazaarvoice_staging.stage import stage, verify


def make_csv(path, headers, rows):
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=headers)
        writer.writeheader()
        writer.writerows(rows)


class HistoricalStagingTests(unittest.TestCase):
    def test_native_and_chunked_network_keep_grains_and_dates(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            catalog = root / "catalog.csv"
            native = root / "native.csv"
            network1 = root / "network1.csv"
            network2 = root / "network2.csv"
            make_csv(catalog, ["Product ID"], [{"Product ID": "native-product"}])
            base = {"Review ID": "r1", "Review Submission Date": "2026-08-20 12:00:00",
                    "Review First Moderated Date": "2026-08-22 12:00:00", "Overall Rating": "4",
                    "Product ID": "native-product"}
            make_csv(native, list(base), [base])
            net = dict(base, **{"Product ID": "network-listing", "Network Destination (Destination Instance)": "retailer-a"})
            make_csv(network1, list(net), [net])
            make_csv(network2, list(net), [dict(net, **{"Network Destination (Destination Instance)": "retailer-b"})])
            result = stage(native_paths=[native], network_paths=[network1, network2], catalog_path=catalog,
                           output_root=root / "runs", run_id="test", expected_network_chunks=["network1.csv", "network2.csv", "network3.csv"])
            run = root / "runs/test"
            rows = [json.loads(line) for line in (run / "staged.jsonl").read_text().splitlines()]
            self.assertEqual(len(rows), 3)
            self.assertEqual(rows[0]["catalog_join_state"], "exact_catalog_product_id")
            self.assertEqual(rows[0]["review_submission_date"], "2026-08-20")
            self.assertEqual(rows[0]["review_first_moderated_date"], "2026-08-22")
            self.assertTrue(all(r["catalog_join_state"] == "network_product_id_unmapped" for r in rows[1:]))
            self.assertEqual(result["quarantined_rows"], 0)
            reconciliation = json.loads((run / "august_reconciliation.json").read_text())
            self.assertEqual(reconciliation["missing_expected_network_chunks"], ["network3.csv"])
            self.assertFalse(reconciliation["client_benchmark_reconciled"])
            self.assertTrue(verify(run))
            with self.assertRaises(FileExistsError):
                stage(native_paths=[native], network_paths=[], catalog_path=catalog,
                      output_root=root / "runs", run_id="test")
            (run / "raw" / result["raw_evidence"][1]["stored_path"].split("/")[-1]).chmod(0o644)
            (run / result["raw_evidence"][1]["stored_path"]).write_text("altered")
            self.assertFalse(verify(run))

    def test_complete_supported_dates_and_timestamps(self):
        for value in ('2024-02-29', '2026-08-01 23:59:59', '2026-08-01T01:02:03.123456Z', '2026-08-01T23:30:00-05:00'):
            with self.subTest(value=value):
                self.assertEqual(observed_date(value), value[:10])
        for value in ('2026-08-01 99:99:99', '2026-08-01Tbanana', '2026-02-29', '2026-08-01 12:00:00 trailing', '2026-08-01T12:00:00+01:70'):
            with self.subTest(value=value):
                self.assertIsNone(observed_date(value))

    def test_noninteger_and_invalid_timestamp_rows_quarantined(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            catalog, native = root / 'catalog.csv', root / 'native.csv'
            make_csv(catalog, ['Product ID'], [{'Product ID':'p'}])
            base = {'Review ID':'valid', 'Product ID':'p', 'Overall Rating':'5',
                    'Review Submission Date':'2026-08-01 12:00:00', 'Review First Moderated Date':''}
            rows = [base, dict(base, **{'Review ID':'fractional', 'Overall Rating':'4.5'}),
                    dict(base, **{'Review ID':'badtime', 'Review Submission Date':'2026-08-01 99:99:99'}),
                    dict(base, **{'Review ID':'badmoderation', 'Review First Moderated Date':'2026-08-01Tbanana'})]
            make_csv(native, list(base), rows)
            result = stage(native_paths=[native],network_paths=[],catalog_path=catalog,output_root=root/'runs',run_id='validation')
            self.assertEqual(result['staged_rows'],1)
            self.assertEqual(result['quarantined_rows'],3)
            self.assertEqual(result['quarantine_reason_counts'], {'invalid_moderation_date':1, 'missing_or_invalid_submission_date':1, 'noninteger_rating':1})

    def test_conflict_and_missing_identity_quarantine(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            catalog, network1, network2 = (root / name for name in ("catalog.csv", "n1.csv", "n2.csv"))
            make_csv(catalog, ["Product ID"], [{"Product ID": "p"}])
            row = {"Review ID": "r", "Review Submission Date": "2026-08-01", "Review First Moderated Date": "",
                   "Overall Rating": "5", "Product ID": "network-p", "Network Destination (Destination Instance)": "d"}
            make_csv(network1, list(row), [row])
            make_csv(network2, list(row), [dict(row, **{"Overall Rating": "1"}), dict(row, **{"Review ID": ""})])
            result = stage(native_paths=[], network_paths=[network1, network2], catalog_path=catalog,
                           output_root=root / "runs", run_id="conflicts")
            self.assertEqual(result["staged_rows"], 1)
            self.assertEqual(result["quarantined_rows"], 2)
            self.assertEqual(result["quarantine_reason_counts"]["conflicting_review_identity"], 1)
            self.assertEqual(result["quarantine_reason_counts"]["missing_review_id"], 1)


if __name__ == "__main__":
    unittest.main()
