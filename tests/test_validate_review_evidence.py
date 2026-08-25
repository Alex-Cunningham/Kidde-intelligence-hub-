from __future__ import annotations

import unittest

from scripts.validate_review_evidence import build_review_evidence_report


class ReviewEvidenceValidationTests(unittest.TestCase):
    def test_validator_executes_select_statements_only(self) -> None:
        cursor = RecordingCursor()
        report = build_review_evidence_report(cursor)
        self.assertIn("reviews", report)
        self.assertIn("ratings_by_evidence_type", report)
        self.assertIn("mappings_by_status", report)
        self.assertIn("integrity", report)
        self.assertTrue(cursor.queries)
        self.assertTrue(
            all(query.lstrip().upper().startswith("SELECT") for query in cursor.queries)
        )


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
