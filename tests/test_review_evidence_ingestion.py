from __future__ import annotations

import copy
import io
import unittest
from contextlib import contextmanager, redirect_stdout
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from pydantic import ValidationError

from scripts.ingest_review_evidence import main
from src.database.review_ingestion import (
    ReviewEvidenceConflict,
    ReviewEvidenceIngestionService,
    ReviewIngestionRepository,
    ReviewMappingDecision,
    SkuCandidate,
    decide_review_sku_mappings,
)
from src.models.evidence import RatingEvidenceType, ReviewSkuMappingStatus
from src.models.reviews import CollectedReview
from src.processing.review_evidence_loader import load_review_evidence


EVIDENCE = Path("exports/preliminary_findings_2026-08-22.json")
NOW = datetime(2026, 8, 24, 20, tzinfo=timezone.utc)


def _review(**updates) -> CollectedReview:
    data = {
        "source_name": "ebay.com",
        "canonical_source_name": "eBay US",
        "retailer_name": "eBay",
        "brand_name": "Kidde",
        "category_name": "Smoke Alarm",
        "product_name": "10-Year Smoke Alarm",
        "model_sku": "20SD10 / 21031466",
        "listing_url": "https://www.ebay.com/itm/123",
        "external_review_id": None,
        "review_url": "https://www.ebay.com/itm/123",
        "reviewer_display_name": "reviewer",
        "review_title": "Works",
        "review_text": "Easy to install.",
        "star_rating": 5,
        "rating_scale": 5,
        "rating_evidence_type": "calculated",
        "rating_evidence_notes": "Displayed corpus stated all ratings were five stars.",
        "review_date": "2026-08-01",
        "collected_at": NOW,
        "is_incentivized": False,
        "is_verified_purchase": True,
        "raw_metadata": {"evidence_origin": "test"},
    }
    data.update(updates)
    return CollectedReview.model_validate(data)


class ReviewEvidenceLoaderTests(unittest.TestCase):
    def test_reviewed_export_loads_all_58_with_provenance(self) -> None:
        loaded = load_review_evidence(EVIDENCE)
        self.assertEqual((loaded.input_records, len(loaded.reviews)), (58, 58))
        self.assertEqual(len(loaded.rejected_records), 0)
        self.assertEqual(
            sum(review.rating_evidence_type.value == "calculated" for review in loaded.reviews),
            19,
        )
        self.assertEqual(
            sum(review.rating_evidence_type.value == "source_observed" for review in loaded.reviews),
            39,
        )
        self.assertEqual(sum(review.is_incentivized is True for review in loaded.reviews), 13)
        self.assertTrue(all(review.review_url.startswith("https://") for review in loaded.reviews))
        self.assertTrue(all(review.raw_metadata["dataset_review_id"] for review in loaded.reviews))

    def test_missing_source_review_id_uses_deterministic_fingerprint(self) -> None:
        review = _review(external_review_id=None)
        self.assertEqual(review.review_fingerprint, review.model_copy().review_fingerprint)
        changed_source = review.model_copy(
            update={"source_name": "ebay.ca", "canonical_source_name": "eBay Canada"}
        )
        self.assertNotEqual(review.review_fingerprint, changed_source.review_fingerprint)

    def test_missing_rating_is_preserved_and_requires_missing_type(self) -> None:
        missing = _review(
            star_rating=None,
            rating_evidence_type="missing",
            rating_evidence_notes="Source did not expose an individual rating.",
        )
        self.assertIsNone(missing.star_rating)
        with self.assertRaisesRegex(ValidationError, "missing rating"):
            _review(star_rating=None, rating_evidence_type="source_observed")


class ReviewIdentityTests(unittest.TestCase):
    def test_exact_review_sku_mapping_requires_same_listing_product(self) -> None:
        decisions = decide_review_sku_mappings(
            ("20SD10", "21031466"),
            (SkuCandidate(10, 20, ("20SD10", "21031466")),),
            listing_product_id=20,
        )
        self.assertEqual(decisions[0].mapping_status, ReviewSkuMappingStatus.EXACT)
        self.assertEqual(decisions[0].product_sku_id, 10)

    def test_mismatched_sku_listing_is_rejected_not_forced(self) -> None:
        decisions = decide_review_sku_mappings(
            ("20SD10",),
            (SkuCandidate(10, 20, ("20SD10",)),),
            listing_product_id=99,
        )
        self.assertEqual(
            decisions[0].mapping_status,
            ReviewSkuMappingStatus.REJECTED_CROSS_VARIANT,
        )

    def test_multiple_skus_remain_candidates(self) -> None:
        decisions = decide_review_sku_mappings(
            ("MODEL-1",),
            (
                SkuCandidate(10, 20, ("MODEL-1",)),
                SkuCandidate(11, 20, ("MODEL-1",)),
            ),
            listing_product_id=20,
        )
        self.assertEqual(
            {decision.mapping_status for decision in decisions},
            {ReviewSkuMappingStatus.CANDIDATE},
        )

    def test_no_existing_sku_is_preserved_as_ambiguous_decision(self) -> None:
        decisions = decide_review_sku_mappings(
            ("UNKNOWN",), (), listing_product_id=None
        )
        self.assertEqual(
            decisions[0].mapping_status,
            ReviewSkuMappingStatus.POOLED_VARIANT_AMBIGUOUS,
        )
        self.assertIsNone(decisions[0].product_sku_id)

    def test_repository_creates_only_missing_reviewed_identity_and_maps_exactly(self) -> None:
        hub = Mock()
        hub.resolve_brand.return_value = 1
        hub.resolve_category.return_value = 2
        repository = ReviewIngestionRepository(hub_repository=hub)
        cursor = IdentityCursor()
        resolution = repository.resolve_identity(
            cursor, _review(), source_id=5, collection_run_id=9
        )
        self.assertTrue(resolution.product_created)
        self.assertTrue(resolution.sku_created)
        self.assertTrue(resolution.listing_created)
        self.assertEqual(resolution.product_id, 100)
        self.assertEqual(resolution.listing_id, 300)
        self.assertEqual(
            resolution.mapping_decisions[0].mapping_status,
            ReviewSkuMappingStatus.EXACT,
        )
        self.assertEqual(resolution.mapping_decisions[0].product_sku_id, 200)

    def test_repository_rejects_existing_listing_sku_product_mismatch(self) -> None:
        hub = Mock()
        hub.resolve_brand.return_value = 1
        repository = ReviewIngestionRepository(hub_repository=hub)
        cursor = IdentityCursor(
            listing_rows=[(300, 100, 1)],
            sku_rows=[(200, 999, "20SD10", "21031466", None, None)],
        )
        resolution = repository.resolve_identity(
            cursor, _review(), source_id=5, collection_run_id=9
        )
        self.assertFalse(resolution.product_created)
        self.assertFalse(resolution.sku_created)
        self.assertEqual(resolution.product_id, 100)
        self.assertEqual(
            resolution.mapping_decisions[0].mapping_status,
            ReviewSkuMappingStatus.REJECTED_CROSS_VARIANT,
        )

    def test_repository_rejects_conflicting_confirmed_listing_variant(self) -> None:
        hub = Mock()
        hub.resolve_brand.return_value = 1
        repository = ReviewIngestionRepository(hub_repository=hub)
        cursor = IdentityCursor(
            listing_rows=[(300, 100, 1)],
            sku_rows=[(200, 100, "20SD10", "21031466", None, None)],
            listing_sku_rows=[(201,)],
        )
        resolution = repository.resolve_identity(
            cursor, _review(), source_id=5, collection_run_id=9
        )
        self.assertEqual(
            resolution.mapping_decisions[0].mapping_status,
            ReviewSkuMappingStatus.REJECTED_CROSS_VARIANT,
        )
        self.assertEqual(resolution.mapping_decisions[0].product_sku_id, 200)


class ReviewPersistenceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.repository = ReviewIngestionRepository()

    def test_idempotent_review_and_mapping_rerun_reuses_existing_rows(self) -> None:
        cursor = PersistenceCursor()
        review = _review()
        first_id, first_action = self.repository._insert_or_reuse_review(
            cursor, review, source_id=5, listing_id=7, collection_run_id=9
        )
        second_id, second_action = self.repository._insert_or_reuse_review(
            cursor, review, source_id=5, listing_id=7, collection_run_id=10
        )
        decision = ReviewMappingDecision(
            ReviewSkuMappingStatus.EXACT,
            12,
            Decimal("1.0000"),
            "Exact model match.",
        )
        mapping_actions = (
            self.repository._insert_or_reuse_mapping(cursor, first_id, decision),
            self.repository._insert_or_reuse_mapping(cursor, first_id, decision),
        )
        self.assertEqual((first_id, second_id), (1, 1))
        self.assertEqual((first_action, second_action), ("inserted", "reused"))
        self.assertEqual(mapping_actions, ("inserted", "reused"))
        self.assertEqual(cursor.review_inserts, 1)
        self.assertEqual(cursor.mapping_inserts, 1)
        self.assertTrue(
            all(query.count("?") == len(args) for query, args in cursor.calls)
        )

    def test_observed_rating_is_never_overwritten_by_calculated_rating(self) -> None:
        cursor = PersistenceCursor()
        observed = _review(
            external_review_id="source-1",
            rating_evidence_type="source_observed",
            rating_evidence_notes="Individual source rating.",
        )
        self.repository._insert_or_reuse_review(
            cursor, observed, source_id=5, listing_id=7, collection_run_id=9
        )
        calculated_data = observed.model_dump()
        calculated_data.update(
            rating_evidence_type=RatingEvidenceType.CALCULATED,
            rating_evidence_notes="Reconstructed.",
        )
        calculated = CollectedReview.model_validate(calculated_data)
        with self.assertRaisesRegex(ReviewEvidenceConflict, "conflicting immutable"):
            self.repository._insert_or_reuse_review(
                cursor, calculated, source_id=5, listing_id=7, collection_run_id=10
            )
        self.assertEqual(cursor.reviews[0][3], "source_observed")


class ReviewCliAndFailureTests(unittest.TestCase):
    @patch("scripts.ingest_review_evidence.ReviewEvidenceIngestionService")
    def test_default_dry_run_does_not_construct_service_or_contact_azure(
        self, service: Mock
    ) -> None:
        output = io.StringIO()
        with redirect_stdout(output):
            result = main(["--file", str(EVIDENCE)])
        self.assertEqual(result, 0)
        service.assert_not_called()
        self.assertIn('"reviews_valid": 58', output.getvalue())
        self.assertIn('"azure_contacted_during_preview": false', output.getvalue())

    @patch("scripts.ingest_review_evidence.Settings.from_env")
    @patch("scripts.ingest_review_evidence.ReviewEvidenceIngestionService")
    def test_write_flag_requires_environment_gate(
        self, service: Mock, settings: Mock
    ) -> None:
        settings.return_value = SimpleNamespace(allow_azure_sql_writes=False)
        with redirect_stdout(io.StringIO()):
            result = main(["--file", str(EVIDENCE), "--write-db"])
        self.assertEqual(result, 3)
        service.assert_not_called()

    def test_ingestion_failure_report_is_sanitized(self) -> None:
        service = ReviewEvidenceIngestionService.__new__(ReviewEvidenceIngestionService)
        service.connection_factory = FakeConnectionFactory()
        service.hub_repository = FakeHubRepository()
        service.repository = Mock()
        service.repository.ingest_review.side_effect = RuntimeError(
            "token=secret-value database failure"
        )
        summary = service.ingest([_review()])
        self.assertEqual(summary.records_failed, 1)
        self.assertIn("[REDACTED]", summary.failures[0].message)
        self.assertNotIn("secret-value", summary.failures[0].message)

    def test_service_constructor_preserves_environment_write_gate(self) -> None:
        with self.assertRaises(PermissionError):
            ReviewEvidenceIngestionService(
                SimpleNamespace(allow_azure_sql_writes=False)
            )


class PersistenceCursor:
    def __init__(self) -> None:
        self.current: list[tuple] = []
        self.reviews: list[tuple] = []
        self.mappings: list[tuple] = []
        self.review_inserts = 0
        self.mapping_inserts = 0
        self.calls: list[tuple[str, tuple]] = []

    def execute(self, query: str, *args):
        self.calls.append((query, args))
        if "FROM dbo.reviews WITH (UPDLOCK, HOLDLOCK)" in query:
            source_id, external_id, _, fingerprint = args
            self.current = [
                row
                for row in self.reviews
                if row[6] == source_id
                and ((external_id is not None and row[7] == external_id) or row[8] == fingerprint)
            ]
        elif "INSERT INTO dbo.reviews" in query:
            self.review_inserts += 1
            review_id = len(self.reviews) + 1
            row = (
                review_id,
                args[1],
                args[5],
                args[7],
                args[10],
                args[11],
                args[0],
                args[2],
                args[4],
            )
            self.reviews.append(row)
            self.current = [(review_id,)]
        elif "FROM dbo.review_sku_mappings WITH (UPDLOCK, HOLDLOCK)" in query:
            review_id = args[0]
            if "mapping_status = 'exact'" in query:
                self.current = [
                    (mapping[1],)
                    for mapping in self.mappings
                    if mapping[0] == review_id and mapping[2] == "exact"
                ][:1]
            else:
                status, sku_id = args[1], args[2]
                self.current = [
                    (index + 1,)
                    for index, mapping in enumerate(self.mappings)
                    if mapping == (review_id, sku_id, status)
                ][:1]
        elif "INSERT INTO dbo.review_sku_mappings" in query:
            self.mapping_inserts += 1
            self.mappings.append((args[0], args[1], args[2]))
            self.current = [(self.mapping_inserts,)]
        else:
            self.current = []
        return self

    def fetchone(self):
        return self.current[0] if self.current else None

    def fetchall(self):
        return self.current


class IdentityCursor:
    def __init__(
        self,
        *,
        listing_rows: list[tuple] | None = None,
        sku_rows: list[tuple] | None = None,
        product_rows: list[tuple] | None = None,
        listing_sku_rows: list[tuple] | None = None,
    ) -> None:
        self.listing_rows = listing_rows or []
        self.sku_rows = sku_rows or []
        self.product_rows = product_rows or []
        self.listing_sku_rows = listing_sku_rows or []
        self.current: list[tuple] = []

    def execute(self, query: str, *args):
        if "FROM dbo.product_listings AS pl" in query:
            self.current = self.listing_rows
        elif "FROM dbo.product_skus AS ps" in query:
            self.current = self.sku_rows
        elif "FROM dbo.products WITH (UPDLOCK, HOLDLOCK)" in query:
            self.current = self.product_rows
        elif "FROM dbo.product_listing_skus WITH (UPDLOCK, HOLDLOCK)" in query:
            self.current = self.listing_sku_rows
        elif "INSERT INTO dbo.products" in query:
            self.current = [(100,)]
        elif "INSERT INTO dbo.product_skus" in query:
            self.current = [(200,)]
        elif "INSERT INTO dbo.product_listings" in query:
            self.current = [(300,)]
        else:
            self.current = []
        return self

    def fetchone(self):
        return self.current[0] if self.current else None

    def fetchall(self):
        return self.current


class FakeConnection:
    def __init__(self) -> None:
        self.cursor_instance = Mock()

    def cursor(self):
        return self.cursor_instance

    def commit(self):
        pass

    def rollback(self):
        pass


class FakeConnectionFactory:
    @contextmanager
    def connect(self):
        yield FakeConnection()


class FakeHubRepository:
    def resolve_source(self, cursor, source_name):
        return 5

    def start_run(self, cursor, source_id, collector_name, collector_version):
        return 9

    def complete_run(self, *args, **kwargs):
        pass


if __name__ == "__main__":
    unittest.main()
