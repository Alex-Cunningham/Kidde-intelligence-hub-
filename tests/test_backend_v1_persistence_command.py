from __future__ import annotations

import io
import json
import unittest
from contextlib import contextmanager, redirect_stdout
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from scripts.persist_backend_v1_intelligence import main
from src.database.evidence_repository import EvidenceRecordInspection
from src.intelligence.identity_resolution import (
    BackendV1IdentityResolver,
    IdentityResolutionResult,
)
from src.intelligence.live_schema_preflight import (
    REQUIRED_001_004_OBJECTS,
    build_live_schema_preflight,
)
from src.intelligence.persistence import (
    AnalysisIdentityMap,
    BackendV1AnalysisPersistenceService,
    PersistencePlan,
    PersistenceSummary,
    THEME_TO_GOVERNED_TERM,
)
from src.intelligence.persistence_runner import BackendV1PersistenceRunner
from src.intelligence.validation import validate_dataset_scope
from src.processing.review_evidence_loader import CATEGORY_ALIASES, SOURCE_ALIASES


EXPORT = Path("exports/backend_v1_intelligence_2026-08-24.json")


def load_output() -> dict:
    return json.loads(EXPORT.read_text(encoding="utf-8"))


def identities(output: dict) -> AnalysisIdentityMap:
    return AnalysisIdentityMap(
        review_ids={row["review_id"]: index + 1 for index, row in enumerate(output["sentiment_results"])},
        brand_ids={"First Alert": 1, "Kidde": 2},
        category_ids={"CO Alarm": 1, "Smoke + CO Alarm": 2, "Smoke Alarm": 3},
        product_sku_ids={
            row["scope_reference"]: index + 1
            for index, row in enumerate(output["calculated_metrics"])
            if row["scope_type"] == "product_sku"
        },
        taxonomy_term_ids={
            term: index + 1
            for index, term in enumerate(sorted(set(THEME_TO_GOVERNED_TERM.values())))
        },
    )


class PersistenceCliTests(unittest.TestCase):
    @patch("scripts.persist_backend_v1_intelligence.BackendV1PersistenceRunner")
    def test_default_dry_run_does_not_construct_runner_or_contact_azure(
        self, runner: Mock
    ) -> None:
        output = io.StringIO()
        with redirect_stdout(output):
            result = main(["--file", str(EXPORT)])
        self.assertEqual(result, 0)
        runner.assert_not_called()
        report = json.loads(output.getvalue())
        self.assertFalse(report["writes_enabled"])
        self.assertFalse(report["azure_contacted"])
        self.assertEqual(report["expected_creates_if_database_is_empty"]["review_analyses"], 58)

    @patch("scripts.persist_backend_v1_intelligence.BackendV1PersistenceRunner")
    @patch("scripts.persist_backend_v1_intelligence.Settings.from_env")
    def test_write_requires_environment_gate(
        self, settings: Mock, runner: Mock
    ) -> None:
        settings.return_value = SimpleNamespace(allow_azure_sql_writes=False)
        with redirect_stdout(io.StringIO()):
            result = main(["--file", str(EXPORT), "--write-db"])
        self.assertEqual(result, 3)
        runner.assert_not_called()


class PersistenceRunnerTransactionTests(unittest.TestCase):
    def setUp(self) -> None:
        self.output = load_output()
        self.identity_result = IdentityResolutionResult(
            identities=identities(self.output),
            reviews_resolved=58,
            skus_resolved=12,
            brands_resolved=2,
            categories_resolved=3,
            taxonomy_terms_resolved=9,
            missing=(),
            conflicts=(),
        )
        self.expected = PersistenceSummary(
            review_analyses_inserted=58,
            theme_assignments_inserted=92,
            metrics_inserted=492,
            signals_inserted=31,
            evidence_links_inserted=231,
        )

    def runner(self, connection: "FakeConnection", service: Mock, validator=Mock()) -> BackendV1PersistenceRunner:
        resolver = Mock()
        resolver.resolve.return_value = self.identity_result
        factory = FakeConnectionFactory(connection)
        return BackendV1PersistenceRunner(
            SimpleNamespace(allow_azure_sql_writes=True),
            connection_factory=factory,
            identity_resolver=resolver,
            persistence_service=service,
            validator=validator,
        )

    def test_whole_stage_rolls_back_when_persistence_fails(self) -> None:
        connection = FakeConnection()
        service = Mock()
        service.plan.return_value = PersistencePlan(self.expected)
        service.persist.side_effect = RuntimeError("metric conflict")
        with self.assertRaisesRegex(RuntimeError, "metric conflict"):
            self.runner(connection, service).persist(self.output)
        self.assertEqual(connection.rollback_count, 1)
        self.assertEqual(connection.commit_count, 0)

    def test_post_write_count_failure_rolls_back_all_work(self) -> None:
        connection = FakeConnection()
        service = Mock()
        service.plan.return_value = PersistencePlan(self.expected)
        service.persist.return_value = self.expected
        validator = Mock(return_value={"validation_passed": False, "counts": {}})
        with self.assertRaisesRegex(RuntimeError, "post-write validation"):
            self.runner(connection, service, validator).persist(self.output)
        self.assertEqual(connection.rollback_count, 1)
        self.assertEqual(connection.commit_count, 0)

    def test_success_commits_once_after_validation(self) -> None:
        connection = FakeConnection()
        service = Mock()
        service.plan.return_value = PersistencePlan(self.expected)
        service.persist.return_value = self.expected
        validator = Mock(return_value={"validation_passed": True})
        result = self.runner(connection, service, validator).persist(self.output)
        self.assertTrue(result.committed)
        self.assertEqual(connection.commit_count, 1)
        self.assertEqual(connection.rollback_count, 0)

    def test_read_only_preflight_always_rolls_back_and_never_commits(self) -> None:
        connection = FakeConnection()
        service = Mock()
        service.plan.return_value = PersistencePlan(self.expected)
        result = self.runner(connection, service).read_only_preflight(self.output)
        self.assertFalse(result.committed)
        self.assertEqual(connection.rollback_count, 1)
        self.assertEqual(connection.commit_count, 0)


class IdentityResolutionTests(unittest.TestCase):
    def test_exact_dataset_identities_resolve(self) -> None:
        output = load_output()
        result = BackendV1IdentityResolver().resolve(
            IdentityCursor(output), output, dataset_origin="preliminary_findings_2026-08-22"
        )
        self.assertTrue(result.valid)
        self.assertEqual(result.reviews_resolved, 58)
        self.assertEqual(result.skus_resolved, 12)
        self.assertEqual(result.taxonomy_terms_resolved, 9)

    def test_missing_review_identity_is_reported(self) -> None:
        output = load_output()
        missing_id = output["sentiment_results"][0]["review_id"]
        result = BackendV1IdentityResolver().resolve(
            IdentityCursor(output, missing_review_id=missing_id),
            output,
            dataset_origin="preliminary_findings_2026-08-22",
        )
        self.assertFalse(result.valid)
        self.assertIn(f"review:{missing_id}", result.missing)

    def test_conflicting_listing_and_sku_product_is_rejected(self) -> None:
        output = load_output()
        conflict_id = output["sentiment_results"][0]["review_id"]
        result = BackendV1IdentityResolver().resolve(
            IdentityCursor(output, conflicting_review_id=conflict_id),
            output,
            dataset_origin="preliminary_findings_2026-08-22",
        )
        self.assertFalse(result.valid)
        self.assertTrue(any("listing product" in item for item in result.conflicts))


class PersistencePlanningTests(unittest.TestCase):
    def test_empty_database_plan_and_persistence_match_exact_expected_counts(self) -> None:
        output = load_output()
        repository = CreateRepository()
        service = BackendV1AnalysisPersistenceService(repository)
        resolved = identities(output)
        plan = service.plan(object(), output, resolved)
        self.assertTrue(plan.valid)
        self.assertEqual(plan.expected.review_analyses_inserted, 58)
        self.assertEqual(plan.expected.theme_assignments_inserted, 92)
        self.assertEqual(plan.expected.metrics_inserted, 492)
        self.assertEqual(plan.expected.signals_inserted, 31)
        self.assertEqual(plan.expected.evidence_links_inserted, 231)
        result = service.persist(object(), output, resolved, expected_plan=plan)
        self.assertEqual(result, plan.expected)

    def test_equivalent_rerun_plans_and_persists_only_reuse(self) -> None:
        output = load_output()
        repository = ReuseRepository()
        service = BackendV1AnalysisPersistenceService(repository)
        resolved = identities(output)
        plan = service.plan(object(), output, resolved)
        self.assertTrue(plan.valid)
        self.assertEqual(plan.expected.review_analyses_reused, 58)
        self.assertEqual(plan.expected.theme_assignments_reused, 92)
        self.assertEqual(plan.expected.metrics_reused, 492)
        self.assertEqual(plan.expected.signals_reused, 31)
        self.assertEqual(plan.expected.evidence_links_reused, 231)
        result = service.persist(object(), output, resolved, expected_plan=plan)
        self.assertEqual(result, plan.expected)

    def test_same_key_different_payload_is_a_plan_conflict(self) -> None:
        output = load_output()
        repository = ReuseRepository(conflicting_metric=True)
        plan = BackendV1AnalysisPersistenceService(repository).plan(
            object(), output, identities(output)
        )
        self.assertFalse(plan.valid)
        self.assertTrue(any("calculated_metric" in item for item in plan.conflicts))


class DatasetScopedValidationTests(unittest.TestCase):
    def test_counts_and_keys_are_dataset_scoped(self) -> None:
        output = load_output()
        cursor = DatasetValidationCursor(output)
        report = validate_dataset_scope(cursor, output)
        self.assertTrue(report["validation_passed"])
        self.assertEqual(report["counts"]["reviews"], 58)
        self.assertEqual(report["counts"]["total_evidence_links"], 231)
        self.assertTrue(
            any("evidence_origin" in query for query, _ in cursor.calls),
            "review validation must filter by dataset metadata",
        )


class LiveSchemaPreflightTests(unittest.TestCase):
    def test_helper_uses_selects_only_and_reports_clean_001_004_state(self) -> None:
        output = load_output()
        cursor = SchemaPreflightCursor(output)
        report = build_live_schema_preflight(cursor, output)
        self.assertEqual(report["migration_005_state"], "absent")
        self.assertFalse(report["missing_001_004_objects"])
        self.assertTrue(report["preflight_passed"])
        for query, _ in cursor.calls:
            self.assertTrue(query.lstrip().upper().startswith("SELECT"), query)


class FakeConnection:
    def __init__(self) -> None:
        self.commit_count = 0
        self.rollback_count = 0
        self.cursor_value = object()

    def cursor(self):
        return self.cursor_value

    def commit(self):
        self.commit_count += 1

    def rollback(self):
        self.rollback_count += 1


class FakeConnectionFactory:
    def __init__(self, connection: FakeConnection) -> None:
        self.connection = connection

    @contextmanager
    def connect(self):
        yield self.connection


class RowCursor:
    def __init__(self) -> None:
        self.current: list[tuple] = []

    def fetchall(self):
        return self.current

    def fetchone(self):
        return self.current[0] if self.current else None


class IdentityCursor(RowCursor):
    def __init__(
        self,
        output: dict,
        *,
        missing_review_id: str | None = None,
        conflicting_review_id: str | None = None,
    ) -> None:
        super().__init__()
        self.output = output
        self.missing_review_id = missing_review_id
        self.conflicting_review_id = conflicting_review_id
        logical_skus = sorted(
            {
                f"{row['brand']}|{row['model_sku']}"
                for row in output["sentiment_results"]
            }
        )
        self.sku_ids = {key: index + 100 for index, key in enumerate(logical_skus)}

    def execute(self, query: str, *args):
        if "FROM dbo.reviews AS r" in query:
            rows = []
            for index, review in enumerate(self.output["sentiment_results"], start=1):
                if review["review_id"] == self.missing_review_id:
                    continue
                sku_id = self.sku_ids[f"{review['brand']}|{review['model_sku']}"]
                product_id = sku_id + 1000
                listing_product = (
                    product_id + 1
                    if review["review_id"] == self.conflicting_review_id
                    else product_id
                )
                tokens = [part.strip() for part in review["model_sku"].split("/")]
                rows.append(
                    (
                        review["review_id"],
                        index,
                        SOURCE_ALIASES[review["source"]],
                        Decimal(str(review["rating_used"])),
                        review["rating_evidence_type"],
                        sku_id,
                        "exact",
                        1 if review["brand"] == "First Alert" else 2,
                        review["brand"],
                        1,
                        CATEGORY_ALIASES[review["category"]],
                        product_id,
                        listing_product,
                        tokens[0],
                        tokens[1] if len(tokens) > 1 else None,
                        None,
                        None,
                    )
                )
            self.current = rows
        elif "FROM dbo.brands" in query:
            self.current = [(1, "First Alert"), (2, "Kidde")]
        elif "FROM dbo.product_categories" in query:
            names = sorted(set(args))
            self.current = [(index + 1, name) for index, name in enumerate(names)]
        elif "FROM dbo.review_taxonomy_terms" in query:
            names = sorted(set(args))
            self.current = [(index + 1, name) for index, name in enumerate(names)]
        else:
            raise AssertionError(f"unexpected identity query: {query}")
        return self


class ReuseRepository:
    def __init__(self, *, conflicting_metric: bool = False) -> None:
        self.next_id = 1
        self.conflicting_metric = conflicting_metric
        self.metric_inspections = 0

    def _reuse(self):
        record_id = self.next_id
        self.next_id += 1
        return EvidenceRecordInspection("reuse", record_id)

    def inspect_review_analysis(self, *args, **kwargs):
        return self._reuse()

    def inspect_theme_assignment(self, *args, **kwargs):
        return self._reuse()

    def inspect_calculated_metric(self, *args, **kwargs):
        self.metric_inspections += 1
        if self.conflicting_metric and self.metric_inspections == 1:
            return EvidenceRecordInspection("conflict", 5, ("numeric_value",))
        return self._reuse()

    def inspect_intelligence_signal(self, *args, **kwargs):
        return self._reuse()

    def inspect_signal_evidence(self, *args, **kwargs):
        return self._reuse()

    def insert_or_reuse_review_analysis(self, *args, **kwargs):
        return self._reuse().record_id, "reused"

    def insert_or_reuse_theme_assignment(self, *args, **kwargs):
        return self._reuse().record_id, "reused"

    def insert_or_reuse_calculated_metric(self, *args, **kwargs):
        return self._reuse().record_id, "reused"

    def insert_or_reuse_intelligence_signal(self, *args, **kwargs):
        return self._reuse().record_id, "reused"

    def insert_or_reuse_signal_evidence(self, *args, **kwargs):
        return self._reuse().record_id, "reused"


class CreateRepository(ReuseRepository):
    def _create(self):
        return EvidenceRecordInspection("create")

    def inspect_review_analysis(self, *args, **kwargs):
        return self._create()

    def inspect_theme_assignment(self, *args, **kwargs):
        return self._create()

    def inspect_calculated_metric(self, *args, **kwargs):
        return self._create()

    def inspect_intelligence_signal(self, *args, **kwargs):
        return self._create()

    def inspect_signal_evidence(self, *args, **kwargs):
        return self._create()

    def insert_or_reuse_review_analysis(self, *args, **kwargs):
        return self._reuse().record_id, "inserted"

    def insert_or_reuse_theme_assignment(self, *args, **kwargs):
        return self._reuse().record_id, "inserted"

    def insert_or_reuse_calculated_metric(self, *args, **kwargs):
        return self._reuse().record_id, "inserted"

    def insert_or_reuse_intelligence_signal(self, *args, **kwargs):
        return self._reuse().record_id, "inserted"

    def insert_or_reuse_signal_evidence(self, *args, **kwargs):
        return self._reuse().record_id, "inserted"


class DatasetValidationCursor(RowCursor):
    def __init__(self, output: dict) -> None:
        super().__init__()
        self.output = output
        self.calls: list[tuple[str, tuple]] = []

    def execute(self, query: str, *args):
        self.calls.append((query, args))
        if "SELECT JSON_VALUE(raw_metadata_json" in query:
            self.current = [(row["review_id"],) for row in self.output["sentiment_results"]]
        elif "FROM dbo.review_sku_mappings" in query:
            self.current = [(58,)]
        elif "FROM dbo.review_term_assignments" in query:
            self.current = [(92,)]
        elif "FROM dbo.review_analyses" in query:
            self.current = [(58,)]
        elif "SELECT calculation_key" in query:
            self.current = [(row["calculation_key"],) for row in self.output["calculated_metrics"]]
        elif "SELECT signal_key" in query:
            self.current = [(row["signal_key"],) for row in self.output["intelligence_signals"]]
        elif "ise.evidence_type" in query:
            self.current = [("review", 167), ("calculated_metric", 64)]
        else:
            raise AssertionError(f"unexpected validation query: {query}")
        return self


class SchemaPreflightCursor(RowCursor):
    def __init__(self, output: dict) -> None:
        super().__init__()
        self.output = output
        self.calls: list[tuple[str, tuple]] = []

    def execute(self, query: str, *args):
        self.calls.append((query, args))
        if "FROM sys.tables" in query:
            self.current = [
                (table, "existing_column", "int", 4, False)
                for table in REQUIRED_001_004_OBJECTS
            ]
        elif "FROM dbo.data_sources" in query:
            self.current = []
        elif "FROM dbo.product_skus AS ps" in query:
            rows = []
            seen = set()
            for index, review in enumerate(self.output["sentiment_results"], start=1):
                key = (review["brand"], review["model_sku"])
                if key in seen:
                    continue
                seen.add(key)
                tokens = [part.strip() for part in review["model_sku"].split("/")]
                rows.append(
                    (
                        review["brand"],
                        index,
                        tokens[0],
                        tokens[1] if len(tokens) > 1 else None,
                        None,
                        None,
                    )
                )
            self.current = rows
        elif "AS duplicates" in query:
            self.current = [(0,)]
        else:
            raise AssertionError(f"unexpected schema preflight query: {query}")
        return self


if __name__ == "__main__":
    unittest.main()
