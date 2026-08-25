from __future__ import annotations

import io
import json
import unittest
from contextlib import contextmanager, redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from scripts import remediate_product_categories as cli
from src.database.product_category_remediation import (
    CURRENT_CATEGORY,
    EXPECTED_CATEGORY,
    TARGET_MODELS,
    ComboCategoryRemediationService,
    load_reviewed_combo_evidence,
)
from src.processing.review_evidence_loader import SOURCE_ALIASES


EVIDENCE = Path("exports/preliminary_findings_2026-08-22.json")


class ComboCategoryEvidenceTests(unittest.TestCase):
    def test_governed_evidence_resolves_two_products_and_fourteen_reviews(self) -> None:
        evidence = load_reviewed_combo_evidence(EVIDENCE)
        self.assertEqual(set(evidence.products), set(TARGET_MODELS))
        self.assertEqual(len(evidence.review_rows), 14)
        for product in evidence.products.values():
            self.assertEqual(len(product.review_ids), 7)
            self.assertIn("smoke", product.specifications["sensors"].casefold())
            self.assertIn("co", product.specifications["sensors"].casefold())


class ComboCategoryServiceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.evidence = load_reviewed_combo_evidence(EVIDENCE)
        self.cursor = CategoryCursor(self.evidence)
        self.service = ComboCategoryRemediationService()

    def test_dry_run_traces_all_reviews_to_exact_two_products(self) -> None:
        plan = self.service.inspect(self.cursor, self.evidence)
        self.assertTrue(plan.valid, plan.conflicts)
        self.assertEqual(len(plan.reviews), 14)
        self.assertEqual({row.product_id for row in plan.products}, {101, 102})
        self.assertEqual({row.current_category for row in plan.products}, {CURRENT_CATEGORY})
        self.assertTrue(all(row.expected_category == EXPECTED_CATEGORY for row in plan.reviews))

    def test_conflicting_listing_sku_identity_aborts_plan(self) -> None:
        self.cursor.conflicting_review = next(iter(self.evidence.review_rows))
        plan = self.service.inspect(self.cursor, self.evidence)
        self.assertFalse(plan.valid)
        self.assertTrue(any("relationship conflicts" in value for value in plan.conflicts))

    def test_write_changes_only_the_two_verified_product_categories(self) -> None:
        report = self.service.remediate(self.cursor, self.evidence)
        self.assertEqual(report["updated_product_ids"], [101, 102])
        self.assertEqual(report["unrelated_products_modified"], 0)
        self.assertEqual(report["relationship_changes"], 0)
        self.assertEqual(self.cursor.updated_product_ids, [101, 102])
        self.assertEqual(set(self.cursor.categories.values()), {EXPECTED_CATEGORY})

    def test_idempotent_rerun_reuses_already_correct_products(self) -> None:
        self.service.remediate(self.cursor, self.evidence)
        report = self.service.remediate(self.cursor, self.evidence)
        self.assertEqual(report["updated_product_ids"], [])
        self.assertEqual(report["reused_product_ids"], [101, 102])


class ComboCategoryCliTests(unittest.TestCase):
    def test_default_mode_is_select_only_and_rolls_back(self) -> None:
        evidence = load_reviewed_combo_evidence(EVIDENCE)
        connection = CategoryConnection(CategoryCursor(evidence))
        factory = FakeFactory(connection)
        with (
            patch.object(cli, "AzureSqlConnectionFactory", return_value=factory),
            patch.object(
                cli.Settings,
                "from_env",
                return_value=SimpleNamespace(allow_azure_sql_writes=False),
            ),
            redirect_stdout(io.StringIO()) as output,
        ):
            result = cli.main(["--file", str(EVIDENCE)])
        self.assertEqual(result, 0)
        report = json.loads(output.getvalue())
        self.assertEqual(report["mode"], "dry_run")
        self.assertFalse(report["writes_enabled"])
        self.assertEqual(connection.rollback_count, 1)
        self.assertEqual(connection.commit_count, 0)

    def test_write_requires_both_gates_before_connection(self) -> None:
        with (
            patch.object(
                cli.Settings,
                "from_env",
                return_value=SimpleNamespace(allow_azure_sql_writes=False),
            ),
            patch.object(cli, "AzureSqlConnectionFactory") as factory,
            redirect_stdout(io.StringIO()),
        ):
            result = cli.main(["--file", str(EVIDENCE), "--write-db"])
        self.assertEqual(result, 3)
        factory.assert_not_called()

    def test_write_failure_rolls_back_whole_stage(self) -> None:
        connection = CategoryConnection(Mock())
        factory = FakeFactory(connection)
        service = Mock()
        service.remediate.side_effect = RuntimeError("identity changed")
        with (
            patch.object(cli, "AzureSqlConnectionFactory", return_value=factory),
            patch.object(cli, "ComboCategoryRemediationService", return_value=service),
            patch.object(
                cli.Settings,
                "from_env",
                return_value=SimpleNamespace(allow_azure_sql_writes=True),
            ),
            redirect_stdout(io.StringIO()),
        ):
            result = cli.main(["--file", str(EVIDENCE), "--write-db"])
        self.assertEqual(result, 1)
        self.assertEqual(connection.rollback_count, 1)
        self.assertEqual(connection.commit_count, 0)


class CategoryCursor:
    def __init__(self, evidence) -> None:
        self.evidence = evidence
        self.categories = {101: CURRENT_CATEGORY, 102: CURRENT_CATEGORY}
        self.updated_product_ids: list[int] = []
        self.conflicting_review: str | None = None
        self._rows = []
        self.rowcount = -1

    def execute(self, query: str, *args):
        if "FROM dbo.product_categories" in query:
            self._rows = [(1, CURRENT_CATEGORY), (2, EXPECTED_CATEGORY)]
            self.rowcount = len(self._rows)
        elif "FROM dbo.reviews AS r" in query:
            self._rows = self._review_rows()
            self.rowcount = len(self._rows)
        elif "UPDATE dbo.products" in query:
            expected_category_id, product_id, current_category_id = args
            if (
                expected_category_id == 2
                and current_category_id == 1
                and self.categories.get(product_id) == CURRENT_CATEGORY
            ):
                self.categories[product_id] = EXPECTED_CATEGORY
                self.updated_product_ids.append(product_id)
                self.rowcount = 1
            else:
                self.rowcount = 0
        else:
            raise AssertionError(f"unexpected query: {query}")
        return self

    def fetchall(self):
        return self._rows

    def _review_rows(self):
        rows = []
        database_review_id = 1000
        for model_index, model_sku in enumerate(TARGET_MODELS):
            product_id = 101 + model_index
            product_sku_id = 501 + model_index
            database_name = (
                "Combo Smoke + CO Alarm, 10-Year Battery Powered"
                if model_index == 0
                else "Combo Smoke + CO Alarm, Hardwired with 10-Year Backup Battery and Voice Alerts"
            )
            model_number = model_sku.split(" / ")[0]
            for dataset_review_id in self.evidence.products[model_sku].review_ids:
                review = self.evidence.review_rows[dataset_review_id]
                source_id = 10 + model_index
                listing_product_id = (
                    999 if dataset_review_id == self.conflicting_review else product_id
                )
                rows.append(
                    (
                        dataset_review_id,
                        database_review_id,
                        SOURCE_ALIASES[str(review["source"]).casefold()],
                        review["source_url"],
                        2000 + database_review_id,
                        review["source_url"],
                        product_sku_id,
                        model_number,
                        model_number,
                        product_id,
                        database_name,
                        model_number,
                        self.categories[product_id],
                        listing_product_id,
                        product_id,
                        source_id,
                        source_id,
                        "confirmed",
                    )
                )
                database_review_id += 1
        return rows


class CategoryConnection:
    def __init__(self, cursor) -> None:
        self._cursor = cursor
        self.commit_count = 0
        self.rollback_count = 0

    def cursor(self):
        return self._cursor

    def commit(self):
        self.commit_count += 1

    def rollback(self):
        self.rollback_count += 1


class FakeFactory:
    def __init__(self, connection) -> None:
        self.connection = connection

    @contextmanager
    def connect(self):
        yield self.connection


if __name__ == "__main__":
    unittest.main()
