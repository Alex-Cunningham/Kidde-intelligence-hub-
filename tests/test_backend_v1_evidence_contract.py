from __future__ import annotations

import unittest
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from unittest.mock import Mock, patch

from pydantic import ValidationError

from src.database.evidence_repository import EvidenceRepository
from src.database.evidence_repository import EvidencePayloadConflict
from src.database.migration_validation import validate_migration_005_sql
from src.models.evidence import (
    CalculatedMetric,
    CollectionAttempt,
    DeterministicIntelligenceSignal,
    DeterministicReviewAnalysis,
    ReviewRatingEvidence,
    ReviewSkuMapping,
    SignalEvidenceLink,
)
from scripts import apply_migration_005 as migration_cli
from scripts.apply_migration_005 import execute_migration


MIGRATION = Path("sql/005_backend_v1_evidence_and_operations.sql")
NOW = datetime(2026, 8, 24, 20, 0, tzinfo=timezone.utc)


class MigrationContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.sql = MIGRATION.read_text(encoding="utf-8")

    def test_migration_is_additive_transactional_and_rerun_guarded(self) -> None:
        self.assertIn("SET XACT_ABORT ON", self.sql)
        self.assertIn("BEGIN TRANSACTION", self.sql)
        self.assertIn("COMMIT TRANSACTION", self.sql)
        self.assertIn("ROLLBACK TRANSACTION", self.sql)
        self.assertIn("IF COL_LENGTH(N'dbo.reviews'", self.sql)
        for table in (
            "review_sku_mappings",
            "calculated_metrics",
            "collection_attempts",
            "intelligence_signal_evidence",
        ):
            self.assertIn(f"IF OBJECT_ID(N'dbo.{table}', N'U') IS NULL", self.sql)
        self.assertNotIn("DROP TABLE", self.sql.upper())
        self.assertNotIn("CREATE VIEW", self.sql.upper())

    def test_review_rating_and_mapping_states_are_constrained(self) -> None:
        for value in (
            "source_observed",
            "calculated",
            "missing",
            "exact",
            "candidate",
            "pooled_variant_ambiguous",
            "rejected_cross_variant",
        ):
            self.assertIn(f"'{value}'", self.sql)
        self.assertIn("UX_review_sku_mappings_exact", self.sql)

    def test_review_evidence_sources_are_rerun_safe_and_governed(self) -> None:
        for source in ("eBay US", "eBay Canada", "Walmart Business"):
            self.assertIn(source, self.sql)
        self.assertIn("@review_source_seed", self.sql)
        self.assertIn("A reviewed-evidence source conflicts", self.sql)

    def test_generic_evidence_supports_every_required_target(self) -> None:
        for column in (
            "review_id",
            "calculated_metric_id",
            "price_observation_id",
            "rating_review_observation_id",
            "product_specification_id",
        ):
            self.assertIn(column, self.sql)
        self.assertIn("CK_signal_evidence_target", self.sql)
        self.assertIn("CK_signal_evidence_type", self.sql)
        self.assertIn("UX_intelligence_signals_signal_key", self.sql)

    def test_new_column_references_and_new_table_indexes_are_deferred(self) -> None:
        result = validate_migration_005_sql(self.sql)
        self.assertTrue(result.passed, result.issues)
        self.assertNotRegex(self.sql, r"(?im)^\s*GO\s*$")

    def test_structural_validator_rejects_same_batch_new_column_regression(self) -> None:
        unsafe = self.sql.replace(
            "EXEC sys.sp_executesql N'\n            UPDATE dbo.reviews\n            SET rating_evidence_type =\n                CASE WHEN star_rating IS NULL\n                     THEN ''missing'' ELSE ''source_observed'' END;'",
            "UPDATE dbo.reviews SET rating_evidence_type = 'missing'",
            1,
        )
        result = validate_migration_005_sql(unsafe)
        self.assertFalse(result.passed)
        self.assertTrue(
            any("rating_evidence_type" in issue for issue in result.issues),
            result.issues,
        )

    def test_migration_runner_rolls_back_execution_failure(self) -> None:
        connection = Mock()
        connection.cursor.return_value.execute.side_effect = RuntimeError("SQL failure")
        with self.assertRaisesRegex(RuntimeError, "SQL failure"):
            execute_migration(connection, self.sql)
        connection.rollback.assert_called_once_with()
        connection.commit.assert_not_called()

    def test_migration_runner_defaults_to_no_azure_contact(self) -> None:
        with patch.object(migration_cli, "AzureSqlConnectionFactory") as factory:
            self.assertEqual(migration_cli.main([]), 0)
        factory.assert_not_called()

    def test_migration_runner_requires_environment_write_gate(self) -> None:
        settings = Mock(allow_azure_sql_writes=False)
        with (
            patch.object(migration_cli.Settings, "from_env", return_value=settings),
            patch.object(migration_cli, "AzureSqlConnectionFactory") as factory,
        ):
            self.assertEqual(migration_cli.main(["--write-db"]), 3)
        factory.assert_not_called()


class EvidenceModelTests(unittest.TestCase):
    def test_review_mapping_preserves_ambiguous_mapping_without_a_sku(self) -> None:
        mapping = ReviewSkuMapping(
            review_id=10,
            mapping_status="pooled_variant_ambiguous",
            mapping_rationale="Source page pools multiple alarm variants.",
        )
        self.assertIsNone(mapping.product_sku_id)

    def test_exact_review_mapping_requires_a_sku(self) -> None:
        with self.assertRaisesRegex(ValidationError, "require product_sku_id"):
            ReviewSkuMapping(review_id=10, mapping_status="exact")

    def test_calculated_metric_requires_one_value_and_matching_scope(self) -> None:
        metric = CalculatedMetric(
            calculation_key="panel-2026-08-22|captured_review_count|dataset",
            metric_code="captured_review_count",
            metric_name="Captured review count",
            scope_type="dataset",
            scope_reference="preliminary-panel-2026-08-22",
            numeric_value=58,
            sample_size=58,
            calculation_method="count_retained_reviews",
            calculation_version="1.0.0",
        )
        self.assertEqual(metric.numeric_value, Decimal("58"))
        with self.assertRaisesRegex(ValidationError, "exactly one"):
            metric.model_copy(update={"text_value": "fifty-eight"}).model_validate(
                {**metric.model_dump(), "text_value": "fifty-eight"}
            )

    def test_signal_evidence_type_must_match_its_only_target(self) -> None:
        link = SignalEvidenceLink(
            intelligence_signal_id=7,
            evidence_type="calculated_metric",
            calculated_metric_id=42,
            relevance_score="0.95",
        )
        self.assertEqual(link.calculated_metric_id, 42)
        with self.assertRaisesRegex(ValidationError, "exactly one evidence ID"):
            SignalEvidenceLink(
                intelligence_signal_id=7,
                evidence_type="review",
                calculated_metric_id=42,
            )


class EvidenceRepositoryTests(unittest.TestCase):
    def setUp(self) -> None:
        self.repository = EvidenceRepository()

    def test_calculated_metric_insert_and_read_are_schema_exact(self) -> None:
        metric = CalculatedMetric(
            calculation_key="panel|theme_count|installation",
            metric_code="theme_count",
            metric_name="Installation theme count",
            scope_type="dataset",
            scope_reference="panel",
            numeric_value=25,
            numerator=25,
            denominator=58,
            sample_size=58,
            calculation_method="count_distinct_review_ids",
            calculation_version="1.0.0",
            calculated_at=NOW,
            calculation_metadata={"theme": "installation_setup"},
        )
        cursor = RecordingCursor([[(91,)]])
        self.assertEqual(self.repository.insert_calculated_metric(cursor, metric), 91)
        query, args = cursor.calls[0]
        self.assertIn("INSERT INTO dbo.calculated_metrics", query)
        self.assertEqual(query.count("?"), len(args))
        self.assertEqual(args[0], metric.calculation_key)
        self.assertEqual(args[-1], '{"theme": "installation_setup"}')

    def test_calculated_metric_same_key_different_payload_conflicts(self) -> None:
        metric = CalculatedMetric(
            calculation_key="panel|captured_review_count",
            metric_code="captured_review_count",
            metric_name="Captured review count",
            scope_type="dataset",
            scope_reference="panel",
            numeric_value=58,
            numerator=58,
            denominator=58,
            sample_size=58,
            calculation_method="count_distinct_review_ids",
            calculation_version="1.0.0",
            calculated_at=NOW,
        )
        stored = (
            91,
            "captured_review_count",
            "Captured review count",
            "dataset",
            None,
            None,
            None,
            None,
            None,
            None,
            None,
            "panel",
            Decimal("57"),
            None,
            None,
            Decimal("58"),
            Decimal("58"),
            58,
            "count_distinct_review_ids",
            "1.0.0",
            None,
            None,
            "{}",
        )
        cursor = RecordingCursor([[stored]])
        with self.assertRaisesRegex(EvidencePayloadConflict, "numeric_value"):
            self.repository.insert_or_reuse_calculated_metric(cursor, metric)

    def test_review_rating_evidence_update_is_metadata_only(self) -> None:
        cursor = RecordingCursor([[]])
        self.repository.update_review_rating_evidence(
            cursor,
            ReviewRatingEvidence(
                review_id=10,
                rating_evidence_type="calculated",
                rating_evidence_notes="Reconstructed from the displayed corpus.",
            ),
        )
        query, args = cursor.calls[0]
        self.assertIn("UPDATE dbo.reviews", query)
        self.assertNotIn("star_rating =", query)
        self.assertEqual(args, ("calculated", "Reconstructed from the displayed corpus.", 10))

    def test_review_sku_mapping_insert_preserves_rejected_relationship(self) -> None:
        mapping = ReviewSkuMapping(
            review_id=10,
            product_sku_id=200,
            mapping_status="rejected_cross_variant",
            confidence_score="1.0",
            mapping_rationale="Review explicitly names a different pack size.",
            reviewed_by="analyst@example.com",
            reviewed_at=NOW,
        )
        cursor = RecordingCursor([[(55,)]])
        self.assertEqual(self.repository.insert_review_sku_mapping(cursor, mapping), 55)
        query, args = cursor.calls[0]
        self.assertIn("INSERT INTO dbo.review_sku_mappings", query)
        self.assertEqual(query.count("?"), len(args))
        self.assertEqual(args[2], "rejected_cross_variant")

    def test_collection_attempt_sanitizes_secret_like_error_values(self) -> None:
        attempt = CollectionAttempt(
            source_id=2,
            entity_type="product_url",
            entity_reference="MODEL-1",
            request_url="https://user:password@example.test/product?token=secret-value",
            collection_stage="collection",
            attempt_status="failed",
            error_category="source_unavailable",
            is_retryable=True,
            retry_state="pending",
            sanitized_error_message="token=secret-value request failed",
            attempted_at=NOW,
        )
        cursor = RecordingCursor([[(33,)]])
        self.assertEqual(self.repository.insert_collection_attempt(cursor, attempt), 33)
        query, args = cursor.calls[0]
        self.assertIn("INSERT INTO dbo.collection_attempts", query)
        self.assertEqual(query.count("?"), len(args))
        self.assertNotIn("password", args[4])
        self.assertNotIn("secret-value", args[4])
        self.assertIn("[REDACTED]", args[11])
        self.assertNotIn("secret-value", args[11])

    def test_review_evidence_read_preserves_all_mapping_states(self) -> None:
        review_row = (
            10,
            2,
            30,
            Decimal("5.00"),
            Decimal("5.00"),
            "calculated",
            "Reconstructed from displayed corpus.",
            "https://example.test/review/10",
            NOW,
        )
        mapping_rows = [
            (1, 10, 101, "candidate", Decimal("0.7000"), "Model token", "rule", NOW, None, None),
            (2, 10, 102, "rejected_cross_variant", Decimal("1.0000"), "Different pack", "human", NOW, "analyst", NOW),
        ]
        cursor = RecordingCursor([[review_row], mapping_rows])
        result = self.repository.get_review_evidence(cursor, 10)
        self.assertEqual(result["rating_evidence_type"], "calculated")
        self.assertEqual(
            [item["mapping_status"] for item in result["sku_mappings"]],
            ["candidate", "rejected_cross_variant"],
        )

    def test_generic_signal_evidence_insert_supports_non_review_evidence(self) -> None:
        link = SignalEvidenceLink(
            intelligence_signal_id=4,
            evidence_type="price_observation",
            price_observation_id=99,
            evidence_note="Observed price parity.",
        )
        cursor = RecordingCursor([[(70,)]])
        self.assertEqual(self.repository.insert_signal_evidence(cursor, link), 70)
        query, args = cursor.calls[0]
        self.assertIn("INSERT INTO dbo.intelligence_signal_evidence", query)
        self.assertEqual(query.count("?"), len(args))
        self.assertEqual(args[4], 99)

    def test_review_analysis_natural_key_is_reused(self) -> None:
        analysis = DeterministicReviewAnalysis(
            review_id=10,
            overall_sentiment="positive",
            rating_used=5,
            rating_evidence_type="source_observed",
            analysis_version="backend-v1.0.0",
            analyzed_at=NOW,
        )
        cursor = RecordingCursor(
            [[(
                44,
                "positive",
                None,
                None,
                None,
                "unknown",
                None,
                "deterministic-rule-engine",
                "rating-threshold-v1",
                "backend-v1.0.0",
                '{"rating_used": "5", "rating_evidence_type": "source_observed"}',
            )]]
        )
        self.assertEqual(
            self.repository.insert_or_reuse_review_analysis(cursor, analysis),
            (44, "reused"),
        )
        self.assertEqual(len(cursor.calls), 1)
        self.assertIn("WITH (UPDLOCK, HOLDLOCK)", cursor.calls[0][0])

    def test_review_analysis_insert_is_schema_exact(self) -> None:
        analysis = DeterministicReviewAnalysis(
            review_id=10,
            overall_sentiment="negative",
            rating_used=1,
            rating_evidence_type="source_observed",
            analysis_version="backend-v1.0.0",
            analyzed_at=NOW,
        )
        cursor = RecordingCursor([[], [], [(45,)]])
        self.assertEqual(
            self.repository.insert_or_reuse_review_analysis(cursor, analysis),
            (45, "inserted"),
        )
        self.assertIn("INSERT INTO dbo.review_analyses", cursor.calls[2][0])
        self.assertTrue(all(query.count("?") == len(args) for query, args in cursor.calls))

    def test_signal_natural_key_is_reused(self) -> None:
        signal = DeterministicIntelligenceSignal(
            signal_key="backend-v1|panel|installation",
            signal_type="strength",
            signal_title="Installation recurs",
            generation_version="backend-v1.0.0",
            generated_at=NOW,
        )
        cursor = RecordingCursor(
            [[(
                51,
                "strength",
                "Installation recurs",
                None,
                None,
                None,
                None,
                None,
                None,
                None,
                None,
                None,
                None,
                "backend-v1-deterministic-analysis",
                "backend-v1.0.0",
                "{}",
            )]]
        )
        self.assertEqual(
            self.repository.insert_or_reuse_intelligence_signal(cursor, signal),
            (51, "reused"),
        )
        self.assertEqual(len(cursor.calls), 1)

    def test_signal_insert_is_schema_exact(self) -> None:
        signal = DeterministicIntelligenceSignal(
            signal_key="backend-v1|panel|battery",
            signal_type="customer_value",
            signal_title="Battery convenience recurs",
            generation_version="backend-v1.0.0",
            generated_at=NOW,
        )
        cursor = RecordingCursor([[], [(52,)]])
        self.assertEqual(
            self.repository.insert_or_reuse_intelligence_signal(cursor, signal),
            (52, "inserted"),
        )
        self.assertIn("INSERT INTO dbo.intelligence_signals", cursor.calls[1][0])
        self.assertTrue(all(query.count("?") == len(args) for query, args in cursor.calls))


class RecordingCursor:
    def __init__(self, responses: list[list[tuple]]) -> None:
        self.responses = list(responses)
        self.calls: list[tuple[str, tuple]] = []
        self.current: list[tuple] = []
        self.rowcount = 1

    def execute(self, query: str, *args):
        self.calls.append((query, args))
        self.current = self.responses.pop(0) if self.responses else []
        return self

    def fetchone(self):
        return self.current[0] if self.current else None

    def fetchall(self):
        return self.current


if __name__ == "__main__":
    unittest.main()
