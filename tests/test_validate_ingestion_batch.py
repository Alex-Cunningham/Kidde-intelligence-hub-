from __future__ import annotations

import unittest

from scripts.validate_ingestion_batch import build_integrity_report


class ReadOnlyBatchValidationTests(unittest.TestCase):
    def test_integrity_report_executes_select_statements_only(self) -> None:
        cursor = RecordingCursor()
        report = build_integrity_report(cursor)
        self.assertIn("products_by_brand", report)
        self.assertIn("duplicate_natural_keys", report)
        self.assertIn("orphaned_relationships", report)
        self.assertTrue(cursor.queries)
        self.assertTrue(all(query.lstrip().upper().startswith("SELECT") for query in cursor.queries))


class RecordingCursor:
    def __init__(self) -> None:
        self.queries: list[str] = []

    def execute(self, query: str):
        self.queries.append(query)
        return self

    def fetchone(self):
        return (0,)

    def fetchall(self):
        return []


if __name__ == "__main__":
    unittest.main()
