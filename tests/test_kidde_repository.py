from __future__ import annotations

import json
import unittest
from contextlib import contextmanager
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import Mock

from src.database.ingestion import ProductIngestionService
from src.database.repository import (
    HubRepository,
    ManualReviewQueueResult,
    MappingConflictError,
)
from src.models.products import NormalizedProduct


def _product() -> NormalizedProduct:
    return NormalizedProduct.model_validate(
        {
            "source_name": "Kidde.com",
            "brand_name": "Kidde",
            "title": "Smoke Alarm, AA Battery Powered",
            "url": "https://www.kidde.com/products/smoke-alarms/smoke-alarm-aa-battery-powered",
            "source_product_id": "20SDR",
            "model_number": "20SDR",
            "manufacturer_sku": "20SDR",
            "category_text": "Smoke Alarm",
            "category_name": "Smoke Alarm",
            "canonical_product_name": "Smoke Alarm, AA Battery Powered",
            "normalized_model_number": "20SDR",
            "normalized_manufacturer_sku": "20SDR",
            "canonical_url": "https://www.kidde.com/products/smoke-alarms/smoke-alarm-aa-battery-powered",
            "mapping_confidence": "0.95",
            "product_family_name": "Iris / Detect",
            "product_family_confidence": "1.0",
            "product_family_evidence": "Kidde.com structured product line: DETECT",
            "lifecycle_status": "current",
            "raw_metadata": {"product_version": "CURRENT"},
        }
    )


def _family_review_product(reason: str, product_line: str | list[str]) -> NormalizedProduct:
    return _product().model_copy(
        update={
            "product_family_name": None,
            "product_family_confidence": None,
            "product_family_evidence": None,
            "family_mapping_review_reason": reason,
            "requires_manual_review": True,
            "review_reason": reason,
            "raw_metadata": {
                "product_version": "CURRENT",
                "manufacturer_product_line": product_line,
            },
        }
    )


class KiddeRepositoryTests(unittest.TestCase):
    def test_ingestion_resolves_collector_brand_and_source(self) -> None:
        repository = Mock()
        repository.resolve_source.return_value = 2
        repository.resolve_brand.return_value = 1
        repository.start_run.return_value = 3
        connection = Mock()
        cursor = Mock()

        class Factory:
            @contextmanager
            def connect(self):
                connection.cursor.return_value = cursor
                yield connection

        service = ProductIngestionService.__new__(ProductIngestionService)
        service.repository = repository
        service.connection_factory = Factory()
        collector = SimpleNamespace(
            source_name="Kidde.com",
            brand_name="Kidde",
            collector_name="kidde_product_catalog",
            collector_version="0.1.0",
        )
        product = _product()
        summary = service.ingest(collector, [product])
        self.assertEqual(summary.status, "succeeded")
        repository.resolve_source.assert_called_once_with(cursor, "Kidde.com")
        repository.resolve_brand.assert_called_once_with(cursor, "Kidde")
        repository.start_run.assert_called_once()
        repository.ingest_product.assert_called_once_with(cursor, product, 1, 2, 3)

    def test_unknown_family_ingests_valid_product_and_counts_success(self) -> None:
        reason = "unrecognized explicit Kidde product line: Ring"
        product = _family_review_product(reason, "Ring")
        repository, connection, cursor = Mock(), Mock(), Mock()
        repository.ingest_product.return_value = 41
        repository.queue_manual_review.return_value = "created"

        summary = ProductIngestionService._ingest_started_run(
            SimpleNamespace(repository=repository),
            connection,
            cursor,
            [product],
            brand_id=1,
            source_id=2,
            run_id=3,
        )

        self.assertEqual((summary.records_succeeded, summary.records_failed), (1, 0))
        self.assertEqual(summary.manual_review_created, 1)
        self.assertEqual(summary.status, "succeeded")
        repository.ingest_product.assert_called_once_with(cursor, product, 1, 2, 3)
        repository.queue_manual_review.assert_called_once_with(
            cursor, product, reason, listing_id=41
        )
        connection.rollback.assert_not_called()

    def test_ambiguous_family_ingests_without_confirmed_membership(self) -> None:
        reason = "ambiguous explicit Kidde product lines: DETECT, Theo"
        product = _family_review_product(reason, ["DETECT", "Theo"])
        repository, connection, cursor = Mock(), Mock(), Mock()
        repository.ingest_product.return_value = 42

        summary = ProductIngestionService._ingest_started_run(
            SimpleNamespace(repository=repository),
            connection,
            cursor,
            [product],
            brand_id=1,
            source_id=2,
            run_id=3,
        )

        self.assertEqual(summary.status, "succeeded")
        repository.ingest_product.assert_called_once()
        repository.queue_manual_review.assert_called_once_with(
            cursor, product, reason, listing_id=42
        )
        self.assertIsNone(product.product_family_name)

    def test_duplicate_family_review_rerun_remains_successful(self) -> None:
        reason = "unrecognized explicit Kidde product line: Smart"
        product = _family_review_product(reason, "Smart")
        repository, connection, cursor = Mock(), Mock(), Mock()
        repository.ingest_product.return_value = 43
        repository.queue_manual_review.side_effect = ["created", "reused"]

        summary = ProductIngestionService._ingest_started_run(
            SimpleNamespace(repository=repository),
            connection,
            cursor,
            [product, product],
            brand_id=1,
            source_id=2,
            run_id=3,
        )

        self.assertEqual((summary.records_succeeded, summary.records_failed), (2, 0))
        self.assertEqual((summary.manual_review_created, summary.manual_review_reused), (1, 1))
        self.assertEqual(repository.ingest_product.call_count, 2)
        self.assertEqual(repository.queue_manual_review.call_count, 2)

    def test_manual_review_queue_reuses_item_and_enriches_context(self) -> None:
        reason = "unrecognized explicit Kidde product line: Ring"
        product = _family_review_product(reason, "Ring")
        cursor = ReviewCursor()
        repository = HubRepository()

        created = repository.queue_manual_review(cursor, product, reason, listing_id=41)
        reused = repository.queue_manual_review(cursor, product, reason, listing_id=41)

        inserts = [call for call in cursor.calls if "INSERT INTO dbo.manual_review_queue" in call[0]]
        updates = [call for call in cursor.calls if "UPDATE dbo.manual_review_queue" in call[0]]
        self.assertEqual(len(inserts), 1)
        self.assertEqual(len(updates), 1)
        self.assertEqual(
            (created, reused),
            (ManualReviewQueueResult("created", 77), ManualReviewQueueResult("reused", 77)),
        )
        context = json.loads(updates[0][1][2])
        self.assertEqual(context["brand_name"], "Kidde")
        self.assertEqual(context["model_number"], "20SDR")
        self.assertEqual(context["manufacturer_product_line"], "Ring")
        self.assertEqual(context["family_mapping_reason"], reason)
        self.assertEqual(updates[0][1][0], 41)

    def test_ingestion_refresh_preserves_existing_review_history(self) -> None:
        reason = "unrecognized explicit Kidde product line: Ring"
        cursor = ReviewCursor()
        cursor.existing = True
        cursor.notes = json.dumps(
            {
                "manufacturer_product_line": "Ring",
                "review_history": [
                    {"action": "reopen", "reviewer": "lead", "at": "2026-08-18T01:00:00Z"}
                ],
            }
        )
        HubRepository().queue_manual_review(
            cursor, _family_review_product(reason, "Ring"), reason, listing_id=41
        )
        refreshed = json.loads(cursor.notes or "{}")
        self.assertEqual(refreshed["manufacturer_product_line"], "Ring")
        self.assertEqual(refreshed["review_history"][0]["action"], "reopen")

    def test_explicit_family_creates_confirmed_primary_membership(self) -> None:
        cursor = FamilyCursor(family_rows=[(7,)], primary_rows=[])
        HubRepository()._upsert_family_membership(cursor, 11, 1, 2, _product())
        insert = next(
            call
            for call in cursor.calls
            if "INSERT INTO dbo.product_family_memberships" in call[0]
        )
        self.assertIn("'primary', 'confirmed'", insert[0])
        self.assertEqual(insert[1][0:3], (11, 7, Decimal("1.0")))

    def test_conflicting_primary_family_routes_as_mapping_conflict(self) -> None:
        cursor = FamilyCursor(
            family_rows=[(7,)], primary_rows=[(9, 8, "Theo", "primary", "confirmed")]
        )
        with self.assertRaisesRegex(MappingConflictError, "conflicts with primary family Theo"):
            HubRepository()._upsert_family_membership(cursor, 11, 1, 2, _product())

    def test_existing_family_membership_updates_provenance(self) -> None:
        cursor = FamilyCursor(
            family_rows=[(7,)],
            primary_rows=[(9, 7, "Iris / Detect", "primary", "candidate")],
        )
        HubRepository()._upsert_family_membership(cursor, 11, 1, 2, _product())
        update = next(
            call
            for call in cursor.calls
            if "UPDATE dbo.product_family_memberships" in call[0]
        )
        self.assertIn("provenance_source_id = ?", update[0])
        self.assertEqual(update[0].count("?"), len(update[1]))
        self.assertEqual(update[1][1], 2)


class FamilyCursor:
    def __init__(self, family_rows: list[tuple], primary_rows: list[tuple]) -> None:
        self.family_rows = family_rows
        self.primary_rows = primary_rows
        self.calls: list[tuple[str, tuple]] = []
        self.current: list[tuple] = []

    def execute(self, query: str, *args):
        self.calls.append((query, args))
        if "SELECT product_family_id FROM dbo.product_families" in query:
            self.current = self.family_rows
        elif "SELECT pfm.product_family_membership_id" in query:
            self.current = self.primary_rows
        else:
            self.current = []
        return self

    def fetchall(self):
        return self.current


class ReviewCursor:
    def __init__(self) -> None:
        self.calls: list[tuple[str, tuple]] = []
        self.existing = False
        self.notes: str | None = None
        self.current: tuple[int] | None = None

    def execute(self, query: str, *args):
        self.calls.append((query, args))
        if "SELECT TOP (1) manual_review_queue_id" in query:
            self.current = (77, self.notes) if self.existing else None
        elif "INSERT INTO dbo.manual_review_queue" in query:
            self.existing = True
            self.notes = args[-1]
            self.current = (77,)
        elif "UPDATE dbo.manual_review_queue" in query:
            self.notes = args[2]
            self.current = None
        else:
            self.current = None
        return self

    def fetchone(self):
        return self.current


if __name__ == "__main__":
    unittest.main()
