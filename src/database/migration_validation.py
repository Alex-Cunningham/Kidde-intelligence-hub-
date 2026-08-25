from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path


MIGRATION_005 = Path("sql/005_backend_v1_evidence_and_operations.sql")

_ADDITIVE_COLUMNS = (
    "rating_evidence_type",
    "rating_evidence_notes",
    "signal_key",
)

_DYNAMIC_OPERATIONS = (
    "UPDATE dbo.reviews",
    "ALTER COLUMN rating_evidence_type",
    "CONSTRAINT DF_reviews_rating_evidence_type",
    "CONSTRAINT CK_reviews_rating_evidence_type",
    "INDEX UX_intelligence_signals_signal_key",
)

_MIGRATION_005_INDEXES = (
    "UX_review_sku_mappings_exact",
    "IX_review_sku_mappings_review_status",
    "IX_review_sku_mappings_sku_status",
    "IX_calculated_metrics_code_scope_time",
    "IX_collection_attempts_run_status",
    "IX_collection_attempts_retry_state",
    "IX_collection_attempts_source_entity",
    "IX_signal_evidence_signal",
    "UX_signal_evidence_review",
    "UX_signal_evidence_metric",
    "UX_signal_evidence_price",
    "UX_signal_evidence_rating",
    "UX_signal_evidence_specification",
    "UX_intelligence_signals_signal_key",
)


@dataclass(frozen=True)
class MigrationStructuralValidation:
    passed: bool
    issues: tuple[str, ...]


def validate_migration_005_sql(sql: str) -> MigrationStructuralValidation:
    """Statically guard the one-batch SQL Server migration contract.

    This does not replace execution by SQL Server. It catches a regression where
    a migration-005 column or index is again compiled statically in the outer
    batch before the additive DDL is visible.
    """

    issues: list[str] = []
    if re.search(r"(?im)^\s*GO\s*(?:--.*)?$", sql):
        issues.append("GO batch separators are not supported by cursor.execute(sql)")

    for token in ("SET XACT_ABORT ON", "BEGIN TRY", "BEGIN TRANSACTION", "COMMIT TRANSACTION", "ROLLBACK TRANSACTION"):
        if token not in sql:
            issues.append(f"missing transactional token: {token}")

    dynamic_bodies = _dynamic_sql_bodies(sql)
    for operation in _DYNAMIC_OPERATIONS:
        if not any(operation.casefold() in body.casefold() for body in dynamic_bodies):
            issues.append(f"new-column operation is not deferred: {operation}")

    for index_name in _MIGRATION_005_INDEXES:
        matching_bodies = [
            body
            for body in dynamic_bodies
            if re.search(rf"\bCREATE\s+(?:UNIQUE\s+)?INDEX\s+{re.escape(index_name)}\b", body, re.IGNORECASE)
        ]
        if len(matching_bodies) != 1:
            issues.append(f"index must be created once through sp_executesql: {index_name}")

    outer_sql = _remove_comments_and_literals(sql)
    allowed_adds = (
        r"ALTER\s+TABLE\s+dbo\.reviews\s+ADD\s+rating_evidence_type\s+VARCHAR\s*\(\s*30\s*\)\s+NULL\s*;",
        r"ALTER\s+TABLE\s+dbo\.reviews\s+ADD\s+rating_evidence_notes\s+NVARCHAR\s*\(\s*1000\s*\)\s+NULL\s*;",
        r"ALTER\s+TABLE\s+dbo\.intelligence_signals\s+ADD\s+signal_key\s+NVARCHAR\s*\(\s*500\s*\)\s+NULL\s*;",
    )
    for pattern in allowed_adds:
        outer_sql = re.sub(pattern, "", outer_sql, flags=re.IGNORECASE)
    for column in _ADDITIVE_COLUMNS:
        if re.search(rf"\b{column}\b", outer_sql, re.IGNORECASE):
            issues.append(f"outer batch statically references newly added column: {column}")

    return MigrationStructuralValidation(passed=not issues, issues=tuple(issues))


def validate_migration_005_file(path: Path = MIGRATION_005) -> MigrationStructuralValidation:
    return validate_migration_005_sql(path.read_text(encoding="utf-8"))


def _dynamic_sql_bodies(sql: str) -> tuple[str, ...]:
    bodies = re.findall(
        r"EXEC\s+sys\.sp_executesql\s+N'((?:''|[^'])*)'\s*;",
        sql,
        flags=re.IGNORECASE | re.DOTALL,
    )
    return tuple(body.replace("''", "'") for body in bodies)


def _remove_comments_and_literals(sql: str) -> str:
    without_block_comments = re.sub(r"/\*.*?\*/", " ", sql, flags=re.DOTALL)
    without_line_comments = re.sub(r"--[^\r\n]*", " ", without_block_comments)
    return re.sub(r"N?'(?:''|[^'])*'", " ", without_line_comments, flags=re.DOTALL)
