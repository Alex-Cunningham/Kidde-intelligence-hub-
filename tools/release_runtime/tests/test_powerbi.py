import copy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pipeline import canonical, metrics, sha
from powerbi import PowerBIHTTP, PowerBIRefresh, RefreshJournal, PublicationError

WORKSPACE = "11111111-1111-1111-1111-111111111111"
MODEL = "22222222-2222-2222-2222-222222222222"
REQUEST = "33333333-3333-3333-3333-333333333333"


class FakeHTTP:
    def __init__(self, envelope):
        self.history = []
        self.envelope = envelope
        self.calls = []
        self.timeout = False
        self.query_error = False
        self.receipt = True
        self.query_live = None

    def request(self, method, url, body=None):
        self.calls.append((method, url, body))
        if method == "GET":
            return 200, {}, {"value": self.history}
        if url.endswith("/refreshes"):
            self.history = [{"requestId": REQUEST, "status": "Unknown"}]
            if self.timeout:
                raise PublicationError("POWER_BI_TRANSPORT_UNCERTAIN")
            return 202, {"x-ms-request-id": REQUEST} if self.receipt else {}, {}
        live = {"[release]": self.envelope["release"], "[sha256]": self.envelope["sha256"]}
        for key in ("total_ratings", "total_reviews", "rating_sum", "top_two_count", "bottom_two_count", "dated_2026"):
            live["[" + key + "]"] = self.envelope["metrics"][key]
        return 200, {}, ({"results": [{"error": {"message": "bad DAX"}}]} if self.query_error else
                         {"results": [{"tables": [{"rows": [self.query_live or live]}]}]})


class PowerBITests(unittest.TestCase):
    def setUp(self):
        rows = [{"ObservationKey": "example/1", "Brand": "Kidde", "Retailer": "Target",
                 "SourceListing": "example", "ProductLabel": "Example", "SourceDate": "2026-01-01",
                 "DateBasis": "submission", "Rating": 4, "ReviewText": None,
                 "EvidenceSHA256": "a" * 64}]
        self.envelope = {"schema_version": 1, "release": "test-release", "rows": rows,
                         "sha256": sha(canonical(rows).encode()), "expected_rows": 1, "metrics": metrics(rows)}
        self.http = FakeHTTP(self.envelope)
        self.journal = RefreshJournal(":memory:")
        self.adapter = PowerBIRefresh(self.http, self.journal, WORKSPACE, MODEL)
        self.addCleanup(self.journal.db.close)

    def posts(self):
        return [c for c in self.http.calls if c[0] == "POST" and c[1].endswith("/refreshes")]

    def complete(self):
        self.adapter.dispatch(self.envelope)
        self.http.history[0]["status"] = "Completed"

    def test_success_requires_refresh_and_live_release_metrics(self):
        self.complete()
        self.assertTrue(self.adapter.verify(self.envelope))
        self.assertEqual(1, len(self.posts()))
        query = next(c[2]['queries'][0]['query'] for c in self.http.calls if c[1].endswith('/executeQueries'))
        self.assertIn("'Recovery Observations'", query)

    def test_unapproved_table_name_is_rejected(self):
        with self.assertRaisesRegex(ValueError,'APPROVED_SOURCE_TABLE_REQUIRED'):
            PowerBIRefresh(self.http,self.journal,WORKSPACE,MODEL,"unapproved' DAX")

    def test_replay_does_not_refresh_twice(self):
        self.complete()
        self.assertTrue(self.adapter.dispatch(self.envelope)["replayed"])
        self.assertEqual(1, len(self.posts()))

    def test_timeout_after_delivery_is_never_reposted(self):
        self.http.timeout = True
        with self.assertRaisesRegex(PublicationError, "UNCERTAIN"):
            self.adapter.dispatch(self.envelope)
        self.adapter.dispatch(self.envelope)
        self.assertEqual(1, len(self.posts()))
        with self.assertRaisesRegex(PublicationError, "RECEIPT_RECONCILIATION"):
            self.adapter.verify(self.envelope)

    def test_missing_receipt_is_not_success(self):
        self.http.receipt = False
        with self.assertRaisesRegex(PublicationError, "RECEIPT_UNCERTAIN"):
            self.adapter.dispatch(self.envelope)
        self.adapter.dispatch(self.envelope)
        self.assertEqual(1, len(self.posts()))

    def test_other_refresh_blocks_dispatch(self):
        self.http.history = [{"requestId": REQUEST, "status": "Unknown"}]
        with self.assertRaisesRegex(PublicationError, "ANOTHER_REFRESH"):
            self.adapter.dispatch(self.envelope)
        self.assertEqual([], self.posts())

    def test_polling_pending_returns_false_without_writes(self):
        self.adapter.dispatch(self.envelope)
        self.assertFalse(self.adapter.verify(self.envelope))
        self.assertEqual(1, len(self.posts()))

    def test_failed_refresh_stops_before_query(self):
        self.complete()
        self.http.history[0]["status"] = "Failed"
        with self.assertRaisesRegex(PublicationError, "REFRESH_FAILED"):
            self.adapter.verify(self.envelope)
        self.assertFalse(any(c[1].endswith("executeQueries") for c in self.http.calls))

    def test_disappeared_request_is_not_assumed_complete(self):
        self.complete()
        self.http.history = []
        with self.assertRaisesRegex(PublicationError, "NOT_IN_HISTORY"):
            self.adapter.verify(self.envelope)

    def test_query_200_with_error_rejected(self):
        self.complete()
        self.http.query_error = True
        with self.assertRaisesRegex(PublicationError, "POSTFLIGHT_MISMATCH"):
            self.adapter.verify(self.envelope)

    def test_wrong_release_or_counts_rejected(self):
        self.complete()
        self.http.query_live = {"[release]": "old-snapshot", "[total_ratings]": 1}
        with self.assertRaisesRegex(PublicationError, "POSTFLIGHT_MISMATCH"):
            self.adapter.verify(self.envelope)

    def test_tampered_envelope_cannot_dispatch(self):
        bad = copy.deepcopy(self.envelope)
        bad["rows"][0]["Rating"] = 5
        with self.assertRaisesRegex(ValueError, "ENVELOPE_MISMATCH"):
            self.adapter.dispatch(bad)
        self.assertEqual([], self.http.calls)

    def test_release_id_reuse_for_another_model_is_rejected(self):
        self.complete()
        other = PowerBIRefresh(self.http, self.journal, MODEL, WORKSPACE)
        with self.assertRaisesRegex(PublicationError, "RELEASE_CONFLICT"):
            other.dispatch(self.envelope)

    def test_invalid_ids_rejected_before_network(self):
        with self.assertRaises(ValueError):
            PowerBIRefresh(self.http, self.journal, "me", MODEL)

    def test_unapproved_host_never_receives_token(self):
        def token():
            self.fail("token callback must not run")
        with self.assertRaisesRegex(PublicationError, "UNAPPROVED"):
            PowerBIHTTP(token).request("GET", "https://example.com/v1.0/myorg/groups/test")


if __name__ == "__main__":
    unittest.main()
