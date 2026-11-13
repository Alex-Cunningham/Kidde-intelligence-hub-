import copy
import json
import tempfile
import unittest
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pipeline import Releases, canonical, sha, metrics


def row(key="Walmart:100", **overrides):
    result = dict(ObservationKey=key, Brand="Kidde", Retailer="Walmart",
                  SourceListing="12345", ProductLabel="Source-observed alarm",
                  SourceDate="2026-10-01", DateBasis="Explicit source submission date",
                  Rating=4, ReviewText=None, EvidenceSHA256="a" * 64)
    result.update(overrides)
    return result


def qualified(rows):
    return dict(rows_sha256=sha(canonical(rows).encode()), proof_manifest_sha256="b"*64,
                source_identity_verified=True, own_product_verified=True,
                source_date_verified=True, importer_first_and_replay_passed=True,
                historical_holds_reconciled=True)


class Sink:
    def __init__(self):
        self.value = None
        self.calls = 0
        self.fail_after_write = False
    def verify(self, envelope):
        return self.value == envelope
    def put(self, envelope, *, idempotency_key):
        assert idempotency_key == envelope["release"]
        self.calls += 1
        self.value = copy.deepcopy(envelope)
        if self.fail_after_write:
            raise TimeoutError("unknown outcome")


class PipelineTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.source = self.root / "baseline.json"
        self.source.write_text(json.dumps([row()]))
        self.original = self.source.read_bytes()
        self.store = Releases(self.root / "internal.sqlite3")
        self.store.seed(self.source, sha(self.original), "baseline", {"Walmart:423286309": "Existing identity conflict"})
    def tearDown(self):
        self.store.db.close()
        self.tmp.cleanup()
    def ingest(self, rows=None, batch="batch", parent="baseline", **kwargs):
        rows = rows if rows is not None else [row("Walmart:101", ReviewText="actual text", Rating=1)]
        return self.store.ingest(batch, parent, rows, qualification=kwargs.get("qualification", qualified(rows)),
                                 destinations=["reporting", "powerbi-source"])
    def test_full_candidate_database_publication_cycle(self):
        result = self.ingest()
        release = result["release"]
        self.assertEqual(self.store.active(), "baseline")
        for name in ["reporting", "powerbi-source"]:
            sink = Sink()
            self.store.publish(release, name, sink)
            self.assertEqual(sink.value["metrics"]["total_ratings"], 2)
        self.store.activate(release)
        self.assertEqual(self.store.active(), release)
        self.assertEqual(self.source.read_bytes(), self.original)
        self.assertEqual(self.store.rows("baseline"), [row()])
    def test_optional_text_omission_is_preserved(self):
        result = self.ingest([row("Walmart:102")])
        self.assertIsNone(self.store.rows(result["release"])[-1]["ReviewText"])
        self.assertEqual(result["metrics"]["total_reviews"], 0)
    def test_required_field_loss_rolls_back(self):
        r = row("Walmart:101");del r["SourceDate"]
        with self.assertRaisesRegex(ValueError, "REQUIRED_FIELD_LOSS"):
            self.ingest([r])
        self.assertEqual(self.store.active(), "baseline")
        self.assertEqual(self.store.db.execute("SELECT count(*) FROM releases").fetchone()[0], 1)
    def test_absent_optional_text_stays_absent(self):
        r = row("Walmart:102");del r["ReviewText"]
        result = self.ingest([r])
        self.assertNotIn("ReviewText", self.store.rows(result["release"])[-1])
        self.assertEqual(result["metrics"]["total_reviews"], 0)
    def test_same_id_revision_retains_original(self):
        result = self.ingest([row(Rating=1)])
        self.assertEqual(result["added"], 0)
        self.assertEqual(result["quarantine"][0]["reason"], "SAME_ID_CONTENT_CONFLICT")
        self.assertEqual(self.store.rows()[0]["Rating"], 4)
    def test_existing_quarantine_is_not_lifted(self):
        result = self.ingest([row("Walmart:423286309")])
        self.assertEqual(result["added"], 0)
        self.assertEqual(result["quarantine"][0]["reason"], "EXISTING_HOLD")
    def test_replay_is_idempotent(self):
        first = self.ingest();second = self.ingest()
        self.assertEqual(first["release"], second["release"])
        self.assertTrue(second["replay"])
        self.assertEqual(self.store.db.execute("SELECT count(*) FROM releases").fetchone()[0], 2)
    def test_batch_name_content_change_is_rejected(self):
        self.ingest()
        with self.assertRaisesRegex(ValueError, "BATCH_ID_REUSED"):
            self.ingest([row("Walmart:102")])
    def test_cross_source_same_id_remains_distinct(self):
        result = self.ingest([row("Target:100", Retailer="Target")])
        self.assertEqual(result["added"], 1)
    def test_stale_parent_cannot_fork_active_release(self):
        with self.assertRaisesRegex(ValueError, "STALE_BASELINE"):
            self.ingest(parent="old")
    def test_schema_valid_is_not_source_qualified(self):
        with self.assertRaisesRegex(ValueError, "SOURCE_QUALIFICATION_REQUIRED"):
            self.ingest(qualification={"schema_valid": True})
    def test_qualification_binds_exact_rows(self):
        with self.assertRaisesRegex(ValueError, "SOURCE_QUALIFICATION_REQUIRED"):
            self.ingest(qualification=qualified([row("Walmart:other")]))
    def test_timeout_after_delivery_reconciles_without_repeating_write(self):
        r = self.ingest()["release"];sink = Sink();sink.fail_after_write = True
        with self.assertRaises(TimeoutError):self.store.publish(r, "reporting", sink)
        self.assertEqual(self.store.active(), "baseline")
        sink.fail_after_write = False
        self.store.publish(r, "reporting", sink)
        self.assertEqual(sink.calls, 1)
    def test_partial_destination_failure_cannot_activate(self):
        r = self.ingest()["release"]
        self.store.publish(r, "reporting", Sink())
        with self.assertRaisesRegex(ValueError, "ALL_DESTINATION_POSTFLIGHTS_REQUIRED"):
            self.store.activate(r)
        self.assertEqual(self.store.active(), "baseline")
    def test_bad_source_hash_cannot_seed(self):
        with self.assertRaisesRegex(ValueError, "HASH_MISMATCH"):
            self.store.seed(self.source, "0"*64, "replacement", {})
    def test_duplicate_incoming_conflict_excludes_both(self):
        result = self.ingest([row("Walmart:102"), row("Walmart:102", Rating=1)])
        self.assertEqual(result["added"], 0)
        self.assertEqual(result["quarantine"][0]["reason"], "INCOMING_ID_CONFLICT")
    def test_weighted_metrics_do_not_average_retailer_averages(self):
        m = metrics([row(Rating=1), row(Rating=5), row(Rating=5)])
        self.assertEqual(m["rating_score"], 11/3)
        self.assertEqual(m["top_two_box"], 2/3)
    def test_invalid_calendar_date_rejected(self):
        with self.assertRaises(ValueError):self.ingest([row("Walmart:102", SourceDate="2026-02-30")])

    def test_interrupted_publication_blocks_competing_batch(self):
        self.ingest()
        with self.assertRaisesRegex(ValueError, "PRIOR_RELEASE_REQUIRES_RECONCILIATION"):
            self.ingest([row("Walmart:102")], batch="second")
        self.assertEqual(self.store.active(), "baseline")

    def test_incoming_conflict_persists_across_batches(self):
        self.ingest([row("Walmart:102"), row("Walmart:102", Rating=1)])
        result = self.ingest([row("Walmart:102")], batch="second")
        self.assertEqual(result["added"], 0)
        self.assertEqual(result["quarantine"][0]["reason"], "EXISTING_HOLD")

    def test_unknown_write_cannot_be_blindly_repeated(self):
        r = self.ingest()["release"]
        class LostReceipt(Sink):
            def verify(self, envelope): return False
        sink = LostReceipt(); sink.fail_after_write = True
        with self.assertRaises(TimeoutError): self.store.publish(r, "reporting", sink)
        sink.fail_after_write = False
        with self.assertRaisesRegex(ValueError, "PUBLICATION_OUTCOME_UNKNOWN"):
            self.store.publish(r, "reporting", sink)
        self.assertEqual(sink.calls, 1)


if __name__ == "__main__":unittest.main()
