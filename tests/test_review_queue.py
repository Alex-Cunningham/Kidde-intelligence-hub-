from __future__ import annotations

import io
import json
import unittest
from contextlib import contextmanager, redirect_stdout
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import Mock, patch

import src.database.review_queue as review_module
from scripts.review_queue import main
from src.database.review_queue import (
    FamilyCodeNotFound,
    QueueItemNotFound,
    ReviewQueueRepository,
    ReviewQueueService,
    ReviewResolutionConflict,
)


NOW = datetime(2026, 8, 18, 12, tzinfo=timezone.utc)


class FamilyReviewCursor:
    def __init__(
        self,
        *,
        queue_exists: bool = True,
        family_exists: bool = True,
        memberships: list[tuple] | None = None,
    ) -> None:
        self.queue_exists = queue_exists
        self.family_exists = family_exists
        self.queue_status = "new"
        self.notes = json.dumps(
            {"manufacturer_product_line": "Ring", "model_number": "MODEL-1"}
        )
        self.memberships = list(memberships or [])
        self.calls: list[tuple[str, tuple]] = []
        self.rows: list[tuple] = []

    def execute(self, query: str, *args):
        self.calls.append((query, args))
        if "FROM dbo.manual_review_queue AS q WITH (UPDLOCK, HOLDLOCK)" in query:
            self.rows = (
                [
                    (
                        7,
                        "product_mapping",
                        self.queue_status,
                        "source_listing",
                        "MODEL-1",
                        41,
                        self.notes,
                        101,
                        2,
                        "https://www.kidde.com/products/smoke-alarms/example",
                        1,
                    )
                ]
                if self.queue_exists
                else []
            )
        elif "FROM dbo.product_families WITH (UPDLOCK, HOLDLOCK)" in query:
            self.rows = [(9, "iris_detect", "Iris / Detect")] if self.family_exists else []
        elif "FROM dbo.product_family_memberships AS pfm WITH (UPDLOCK, HOLDLOCK)" in query:
            self.rows = list(self.memberships)
        elif "INSERT INTO dbo.product_family_memberships" in query:
            self.memberships.append(
                (501, 9, "iris_detect", "Iris / Detect", "primary", "confirmed")
            )
            self.rows = [(501,)]
        elif "UPDATE dbo.product_family_memberships" in query:
            membership_id = int(args[-1])
            self.memberships = [
                (
                    row[0],
                    row[1],
                    row[2],
                    row[3],
                    "primary" if int(row[0]) == membership_id else row[4],
                    "confirmed" if int(row[0]) == membership_id else row[5],
                )
                for row in self.memberships
            ]
            self.rows = []
        elif "SET queue_status = ?" in query:
            self.queue_status = str(args[0])
            self.notes = str(args[3])
            self.rows = []
        elif "SET queue_status = 'new'" in query:
            self.queue_status = "new"
            self.notes = str(args[0])
            self.rows = []
        else:
            self.rows = []
        return self

    def fetchone(self):
        return self.rows[0] if self.rows else None

    def fetchall(self):
        return self.rows


class ReadCursor:
    def __init__(self) -> None:
        self.calls: list[tuple[str, tuple]] = []
        self.rows: list[tuple] = []

    def execute(self, query: str, *args):
        self.calls.append((query, args))
        if "ORDER BY q.priority" in query:
            values = {column: None for column in review_module._LIST_COLUMNS}
            values.update(
                queue_id=7,
                queue_type="product_mapping",
                entity_type="source_listing",
                entity_reference="MODEL-1",
                status="new",
                priority=3,
                reason="unrecognized explicit Kidde product line: Ring",
                listing_id=41,
                product_id=101,
                product_name="Example Alarm",
                sku_model_number="MODEL-1",
                manufacturer_sku="SKU-1",
                manufacturer_product_line="Ring",
                source="Kidde.com",
                created_at=NOW,
            )
            self.rows = [tuple(values[column] for column in review_module._LIST_COLUMNS)]
        elif "WHERE q.manual_review_queue_id = ?" in query:
            values = {column: None for column in review_module._DETAIL_COLUMNS}
            values.update(
                queue_id=7,
                queue_type="product_mapping",
                status="new",
                listing_id=41,
                product_id=101,
                notes=json.dumps(
                    {"manufacturer_product_line": "Ring", "model_number": "MODEL-1"}
                ),
            )
            self.rows = [tuple(values[column] for column in review_module._DETAIL_COLUMNS)]
        elif "FROM dbo.product_family_memberships AS pfm" in query:
            self.rows = [
                (
                    501,
                    "iris_detect",
                    "Iris / Detect",
                    "primary",
                    "confirmed",
                    1,
                    "reviewed",
                    "analyst@example.com",
                    NOW,
                    NOW,
                )
            ]
        else:
            self.rows = []
        return self

    def fetchone(self):
        return self.rows[0] if self.rows else None

    def fetchall(self):
        return self.rows


class ReviewQueueRepositoryTests(unittest.TestCase):
    def setUp(self) -> None:
        self.repository = ReviewQueueRepository(clock=lambda: NOW)

    def test_list_supports_filters_and_renders_readable_fields(self) -> None:
        cursor = ReadCursor()
        items = self.repository.list_items(
            cursor,
            status="new",
            queue_type="product_mapping",
            entity_type="source_listing",
            source="Kidde.com",
            priority=3,
        )
        self.assertEqual(items[0]["queue_id"], 7)
        self.assertEqual(items[0]["manufacturer_product_line"], "Ring")
        self.assertEqual(items[0]["created_at"], "2026-08-18T12:00:00Z")
        query, args = cursor.calls[0]
        self.assertIn("q.queue_status = ?", query)
        self.assertEqual(args, ("new", "product_mapping", "source_listing", "Kidde.com", 3))

    def test_show_includes_stored_context_and_existing_family_memberships(self) -> None:
        item = self.repository.show_item(ReadCursor(), 7)
        self.assertEqual(item["context"]["manufacturer_product_line"], "Ring")
        self.assertEqual(item["family_memberships"][0]["family_code"], "iris_detect")
        self.assertEqual(item["family_memberships"][0]["mapping_status"], "confirmed")

    def test_approve_family_creates_confirmed_membership_and_audit_event(self) -> None:
        cursor = FamilyReviewCursor()
        result = self.repository.approve_family(
            cursor, 7, "iris_detect", "analyst@example.com", "Reviewed datasheet"
        )
        self.assertEqual(result["membership_action"], "created")
        self.assertEqual(cursor.queue_status, "resolved")
        history = json.loads(cursor.notes)["review_history"]
        self.assertEqual(history[-1]["reviewer"], "analyst@example.com")
        self.assertEqual(history[-1]["family_code"], "iris_detect")
        insert = next(query for query, _ in cursor.calls if "INSERT INTO dbo.product_family_memberships" in query)
        self.assertIn("mapping_status", insert)
        self.assertIn("reviewed_at", insert)

    def test_existing_membership_is_reused(self) -> None:
        cursor = FamilyReviewCursor(
            memberships=[(501, 9, "iris_detect", "Iris / Detect", "primary", "confirmed")]
        )
        result = self.repository.approve_family(cursor, 7, "iris_detect", "analyst")
        self.assertEqual(result["membership_action"], "reused")
        self.assertFalse(
            any("INSERT INTO dbo.product_family_memberships" in query for query, _ in cursor.calls)
        )

    def test_duplicate_approval_rerun_does_not_duplicate_membership(self) -> None:
        cursor = FamilyReviewCursor()
        first = self.repository.approve_family(cursor, 7, "iris_detect", "analyst")
        second = self.repository.approve_family(cursor, 7, "iris_detect", "analyst")
        self.assertEqual((first["membership_action"], second["membership_action"]), ("created", "reused"))
        inserts = [query for query, _ in cursor.calls if "INSERT INTO dbo.product_family_memberships" in query]
        self.assertEqual(len(inserts), 1)
        self.assertEqual(len(json.loads(cursor.notes)["review_history"]), 2)

    def test_conflicting_primary_family_stops_safely(self) -> None:
        cursor = FamilyReviewCursor(
            memberships=[(601, 10, "theo", "Theo", "primary", "confirmed")]
        )
        with self.assertRaisesRegex(ReviewResolutionConflict, "conflicting primary"):
            self.repository.approve_family(cursor, 7, "iris_detect", "analyst")
        self.assertEqual(cursor.queue_status, "new")

    def test_dismiss_does_not_modify_family_memberships(self) -> None:
        cursor = FamilyReviewCursor()
        result = self.repository.dismiss(cursor, 7, "analyst", "Not a family signal")
        self.assertEqual(result["status"], "dismissed")
        self.assertFalse(any("product_family_memberships" in query for query, _ in cursor.calls))
        self.assertEqual(json.loads(cursor.notes)["review_history"][-1]["action"], "dismiss")

    def test_reopen_returns_item_to_new_and_preserves_history(self) -> None:
        cursor = FamilyReviewCursor()
        self.repository.dismiss(cursor, 7, "analyst", "Initial dismissal")
        result = self.repository.reopen(cursor, 7, "lead", "Needs another look")
        self.assertEqual(result["status"], "new")
        actions = [item["action"] for item in json.loads(cursor.notes)["review_history"]]
        self.assertEqual(actions, ["dismiss", "reopen"])

    def test_nonexistent_queue_and_family_code_fail(self) -> None:
        with self.assertRaises(QueueItemNotFound):
            self.repository.approve_family(FamilyReviewCursor(queue_exists=False), 99, "x", "a")
        with self.assertRaises(FamilyCodeNotFound):
            self.repository.approve_family(FamilyReviewCursor(family_exists=False), 7, "x", "a")


class ReviewQueueServiceAndCliTests(unittest.TestCase):
    def test_read_only_service_rolls_back_and_never_commits(self) -> None:
        connection = Mock()
        repository = Mock()
        repository.list_items.return_value = []

        class Factory:
            @contextmanager
            def connect(self):
                yield connection

        service = ReviewQueueService(
            SimpleNamespace(allow_azure_sql_writes=False),
            repository=repository,
            connection_factory=Factory(),
        )
        self.assertEqual(service.list_items(status="new"), [])
        connection.rollback.assert_called_once()
        connection.commit.assert_not_called()

    def test_mutation_gate_is_checked_before_connection(self) -> None:
        factory = Mock()
        service = ReviewQueueService(
            SimpleNamespace(allow_azure_sql_writes=False), connection_factory=factory
        )
        with self.assertRaises(PermissionError):
            service.dismiss(7, "analyst", "No")
        factory.connect.assert_not_called()

    def test_list_cli_is_read_only_without_write_gate(self) -> None:
        service = Mock()
        service.list_items.return_value = [{"queue_id": 7}]
        output = io.StringIO()
        with (
            patch(
                "scripts.review_queue.Settings.from_env",
                return_value=SimpleNamespace(allow_azure_sql_writes=False),
            ),
            patch("scripts.review_queue.ReviewQueueService", return_value=service),
            redirect_stdout(output),
        ):
            exit_code = main(["list", "--status", "new"])
        self.assertEqual(exit_code, 0)
        self.assertTrue(json.loads(output.getvalue())["read_only"])
        service.list_items.assert_called_once()

    def test_mutation_cli_requires_environment_gate(self) -> None:
        service = Mock()
        with (
            patch(
                "scripts.review_queue.Settings.from_env",
                return_value=SimpleNamespace(allow_azure_sql_writes=False),
            ),
            patch("scripts.review_queue.ReviewQueueService", return_value=service),
        ):
            exit_code = main(
                ["approve-family", "--id", "7", "--family-code", "iris_detect"]
            )
        self.assertEqual(exit_code, 3)
        service.approve_family.assert_not_called()


if __name__ == "__main__":
    unittest.main()
