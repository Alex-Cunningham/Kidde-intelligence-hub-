from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any


MIGRATION_008 = Path("sql/008_v2_intelligence_persistence_and_serving.sql")

EXPECTED_TABLES = (
    "intelligence_analysis_runs",
    "v2_review_intelligence",
    "v2_review_theme_assignments",
    "v2_calculated_metrics",
    "v2_metric_review_evidence",
    "v2_negative_drivers",
    "v2_negative_driver_sources",
    "v2_customer_language",
    "v2_customer_language_reviews",
    "v2_product_rankings",
    "v2_intelligence_signals",
    "v2_signal_metrics",
    "v2_signal_reviews",
    "v2_opportunity_candidates",
    "v2_opportunity_signals",
    "v2_recommendation_events",
)

EXPECTED_VIEWS = (
    "vw_v2_product_sku_portfolio",
    "vw_v2_listing_current",
    "vw_v2_rating_review_history",
    "vw_v2_review_evidence",
    "vw_v2_review_sentiment_facts",
    "vw_v2_review_theme_facts",
    "vw_v2_scoped_metrics",
    "vw_v2_negative_drivers",
    "vw_v2_customer_language_facts",
    "vw_v2_customer_language_review_facts",
    "vw_v2_product_rankings",
    "vw_v2_intelligence_signals",
    "vw_v2_signal_evidence_facts",
    "vw_v2_opportunity_recommendations",
    "vw_v2_opportunity_signal_facts",
    "vw_v2_comparison_set_members",
    "vw_v2_sku_selector",
)

EXPECTED_INDEXES = (
    "IX_intelligence_runs_dataset_period",
    "IX_v2_review_intelligence_sku",
    "IX_v2_review_theme_code",
    "IX_v2_metrics_scope",
    "IX_v2_negative_drivers_scope",
    "IX_v2_customer_language_rank",
    "IX_v2_product_rankings_rank",
    "IX_v2_intelligence_signals_scope",
    "IX_v2_opportunities_month",
)

V1_VIEWS = (
    "vw_product_sku_master",
    "vw_product_listing_current",
    "vw_review_evidence",
    "vw_review_theme_facts",
    "vw_intelligence_signals",
    "vw_intelligence_signal_evidence_facts",
    "vw_competitive_product_pairs",
)

MIGRATION_008_DEPENDENCIES = (
    "brands", "product_categories", "products", "data_sources", "product_listings",
    "price_observations", "rating_review_observations", "reviews", "review_taxonomy_terms",
    "product_skus", "product_listing_skus", "review_sku_mappings", "sku_identifiers",
    "evidence_datasets", "evidence_dataset_memberships", "comparison_sets", "comparison_set_members",
)

VIEW_GRAINS = {
    "vw_v2_product_sku_portfolio": "sku_key",
    "vw_v2_listing_current": "listing_key",
    "vw_v2_rating_review_history": "rating_observation_key",
    "vw_v2_review_evidence": "dataset_review_key",
    "vw_v2_review_sentiment_facts": "review_sentiment_key",
    "vw_v2_review_theme_facts": "review_theme_key",
    "vw_v2_scoped_metrics": "metric_fact_key",
    "vw_v2_negative_drivers": "negative_driver_key",
    "vw_v2_customer_language_facts": "customer_language_key",
    "vw_v2_customer_language_review_facts": "language_review_key",
    "vw_v2_product_rankings": "product_ranking_key",
    "vw_v2_intelligence_signals": "signal_key",
    "vw_v2_signal_evidence_facts": "signal_evidence_key",
    "vw_v2_opportunity_recommendations": "opportunity_key",
    "vw_v2_opportunity_signal_facts": "opportunity_signal_key",
    "vw_v2_comparison_set_members": "comparison_member_key",
    "vw_v2_sku_selector": "sku_key",
}


@dataclass(frozen=True)
class Migration008Validation:
    passed: bool
    issues: tuple[str, ...]
    tables: tuple[str, ...]
    views: tuple[str, ...]


def validate_migration_008_sql(sql: str) -> Migration008Validation:
    issues: list[str] = []
    upper = sql.upper()
    for token in ("SET XACT_ABORT ON", "BEGIN TRY", "BEGIN TRANSACTION", "COMMIT TRANSACTION", "ROLLBACK TRANSACTION", "sp_executesql"):
        if token not in sql:
            issues.append(f"missing transactional/compilation token: {token}")
    if re.search(r"(?im)^\s*GO\s*(?:--.*)?$", sql):
        issues.append("GO separators are incompatible with the migration runner")
    for destructive in ("DROP TABLE", "DROP VIEW", "DROP COLUMN", "TRUNCATE TABLE", "DELETE FROM", "ALTER TABLE dbo.reviews", "ALTER TABLE dbo.calculated_metrics"):
        if destructive in upper:
            issues.append(f"destructive or V1-mutating operation is prohibited: {destructive}")

    tables = tuple(re.findall(r"CREATE\s+TABLE\s+dbo\.(\w+)", sql, re.IGNORECASE))
    views = tuple(re.findall(r"CREATE\s+OR\s+ALTER\s+VIEW\s+dbo\.(\w+)", sql, re.IGNORECASE))
    migration_columns = _schema_columns(sql)
    repository_columns = _repository_schema_columns()
    repository_columns.update(migration_columns)
    constraint_names: list[str] = []
    for table in EXPECTED_TABLES:
        if tables.count(table) != 1:
            issues.append(f"table must be created exactly once: {table}")
        if f"IF OBJECT_ID(N'dbo.{table}', N'U') IS NULL" not in sql:
            issues.append(f"table is not rerun guarded: {table}")
        body = _table_body(sql, table)
        if not body:
            issues.append(f"unable to parse CREATE TABLE body: {table}")
            continue
        declared = _declared_columns(body)
        duplicate_columns = sorted(
            name for name, count in Counter(value.casefold() for value in declared).items() if count > 1
        )
        for column in duplicate_columns:
            issues.append(f"duplicate column declaration in {table}: {column}")
        if "material_sha256" not in {value.casefold() for value in declared}:
            issues.append(f"table lacks deterministic payload hash: {table}")
        constraint_names.extend(re.findall(r"\bCONSTRAINT\s+(\w+)", body, re.IGNORECASE))
        issues.extend(_validate_table_constraints(table, body, repository_columns))
    for name, count in Counter(value.casefold() for value in constraint_names).items():
        if count > 1:
            issues.append(f"duplicate schema constraint name: {name}")

    issues.extend(_validate_persistence_columns(migration_columns))
    issues.extend(_validate_indexes(sql, repository_columns))
    for view in EXPECTED_VIEWS:
        if views.count(view) != 1:
            issues.append(f"view must be defined exactly once: {view}")
        body = _view_body(sql, view)
        stable_key = VIEW_GRAINS[view]
        if body and stable_key.casefold() not in body.casefold():
            issues.append(f"view lacks documented stable key {stable_key}: {view}")
        if body:
            issues.extend(_validate_view_references(view, body, repository_columns))
            duplicate_outputs = _duplicate_view_outputs(body)
            for column in duplicate_outputs:
                issues.append(f"duplicate output column in {view}: {column}")
    for view in V1_VIEWS:
        if re.search(rf"CREATE\s+OR\s+ALTER\s+VIEW\s+dbo\.{re.escape(view)}\b", sql, re.IGNORECASE):
            issues.append(f"migration 008 must not redefine V1 view: {view}")
    if re.search(r"(?i)SELECT\s+(?:TOP\s*\([^)]*\)\s+)?\*", sql):
        issues.append("serving views must not expose SELECT *")
    for required in (
        "review_date", "collected_date", "observation_date", "signal_period_start",
        "reporting_month", "date_basis", "normalized_rating_5", "evidence_sufficiency",
        "retailer_aggregate_rating", "captured_review_rating", "approved_final_recommendation",
        "comparison_set_members", "vw_v2_sku_selector", "direct_evidence",
    ):
        if required.casefold() not in sql.casefold():
            issues.append(f"missing V2 serving contract fragment: {required}")
    return Migration008Validation(not issues, tuple(issues), tables, views)


def validate_migration_008_file(path: Path = MIGRATION_008) -> Migration008Validation:
    return validate_migration_008_sql(path.read_text(encoding="utf-8"))


def select_only_live_validation(cursor: Any) -> dict[str, Any]:
    """Post-deployment validation contract. Every statement is SELECT-only."""
    present_tables = {str(row[0]) for row in cursor.execute(
        "SELECT name FROM sys.tables WHERE schema_id=SCHEMA_ID(N'dbo') AND (name LIKE 'v2_%' OR name='intelligence_analysis_runs')"
    ).fetchall()}
    present_views = {str(row[0]) for row in cursor.execute(
        "SELECT name FROM sys.views WHERE schema_id=SCHEMA_ID(N'dbo') AND name LIKE 'vw_v2_%'"
    ).fetchall()}
    missing_tables = sorted(set(EXPECTED_TABLES) - present_tables)
    missing_views = sorted(set(EXPECTED_VIEWS) - present_views)
    duplicate_grains: dict[str, int] = {}
    for view, key in VIEW_GRAINS.items():
        if view in present_views:
            row = cursor.execute(
                f"SELECT COUNT_BIG(*) FROM (SELECT [{key}] FROM dbo.[{view}] GROUP BY [{key}] HAVING COUNT_BIG(*)>1) d"
            ).fetchone()
            duplicate_grains[view] = int(row[0])
    return {
        "validation_passed": not missing_tables and not missing_views and not any(duplicate_grains.values()),
        "missing_tables": missing_tables,
        "missing_views": missing_views,
        "duplicate_grains": duplicate_grains,
        "writes_enabled": False,
    }


def select_only_live_preflight(cursor: Any) -> dict[str, Any]:
    """Read-only dependency and partial-state check before migration 008."""
    table_names = {str(row[0]) for row in cursor.execute(
        "SELECT name FROM sys.tables WHERE schema_id=SCHEMA_ID(N'dbo')"
    ).fetchall()}
    view_names = {str(row[0]) for row in cursor.execute(
        "SELECT name FROM sys.views WHERE schema_id=SCHEMA_ID(N'dbo')"
    ).fetchall()}
    object_rows = cursor.execute(
        "SELECT name,type_desc FROM sys.objects WHERE schema_id=SCHEMA_ID(N'dbo') AND "
        "(name=N'intelligence_analysis_runs' OR name LIKE N'v2[_]%' OR name LIKE N'vw[_]v2[_]%' "
        "OR name LIKE N'PK[_]v2[_]%' OR name LIKE N'UQ[_]v2[_]%' OR name LIKE N'FK[_]v2[_]%' "
        "OR name LIKE N'CK[_]v2[_]%' OR name LIKE N'DF[_]v2[_]%' "
        "OR name LIKE N'%[_]intelligence_runs[_]%')"
    ).fetchall()
    index_names = {str(row[0]) for row in cursor.execute(
        "SELECT i.name FROM sys.indexes i JOIN sys.tables t ON t.object_id=i.object_id "
        "WHERE t.schema_id=SCHEMA_ID(N'dbo') AND i.name IS NOT NULL"
    ).fetchall()}
    present_008_tables = sorted(set(EXPECTED_TABLES) & table_names)
    present_008_views = sorted(set(EXPECTED_VIEWS) & view_names)
    present_008_indexes = sorted(set(EXPECTED_INDEXES) & index_names)
    expected_object_names = set(EXPECTED_TABLES) | set(EXPECTED_VIEWS)
    present_008_other_objects = sorted(
        {f"{str(row[1])}:{str(row[0])}" for row in object_rows if str(row[0]) not in expected_object_names}
    )
    table_row_counts: dict[str, int] = {}
    for table in present_008_tables:
        row = cursor.execute(f"SELECT COUNT_BIG(*) FROM dbo.[{table}]").fetchone()
        table_row_counts[table] = int(row[0])
    has_any_artifact = bool(present_008_tables or present_008_views or present_008_indexes or present_008_other_objects)
    has_complete_top_level_schema = (
        len(present_008_tables) == len(EXPECTED_TABLES)
        and len(present_008_views) == len(EXPECTED_VIEWS)
        and len(present_008_indexes) == len(EXPECTED_INDEXES)
    )
    state = "absent" if not has_any_artifact else "complete" if has_complete_top_level_schema else "partial"
    missing_dependencies = sorted(set(MIGRATION_008_DEPENDENCIES) - table_names)
    missing_v1_views = sorted(set(V1_VIEWS) - view_names)
    return {
        "preflight_passed": not missing_dependencies and not missing_v1_views and state in {"absent", "complete"},
        "migration_008_state": state,
        "missing_dependencies": missing_dependencies,
        "missing_v1_views": missing_v1_views,
        "present_008_tables": present_008_tables,
        "present_008_views": present_008_views,
        "present_008_indexes": present_008_indexes,
        "present_008_other_objects": present_008_other_objects,
        "table_row_counts": table_row_counts,
        "writes_enabled": False,
    }


def _table_body(sql: str, table: str) -> str:
    match = re.search(rf"CREATE\s+TABLE\s+dbo\.{re.escape(table)}\s*\((.*?)\n\s*\);", sql, re.IGNORECASE | re.DOTALL)
    return match.group(1) if match else ""


def _view_body(sql: str, view: str) -> str:
    match = re.search(rf"CREATE\s+OR\s+ALTER\s+VIEW\s+dbo\.{re.escape(view)}\s+AS(.*?);'", sql, re.IGNORECASE | re.DOTALL)
    return match.group(1) if match else ""


def _strip_comments(sql: str) -> str:
    return re.sub(r"/\*.*?\*/|--[^\r\n]*", " ", sql, flags=re.DOTALL)


def _split_top_level_csv(value: str) -> list[str]:
    parts: list[str] = []
    start = depth = 0
    in_string = False
    index = 0
    while index < len(value):
        character = value[index]
        if character == "'":
            if in_string and index + 1 < len(value) and value[index + 1] == "'":
                index += 2
                continue
            in_string = not in_string
        elif not in_string:
            if character == "(":
                depth += 1
            elif character == ")":
                depth = max(0, depth - 1)
            elif character == "," and depth == 0:
                parts.append(value[start:index].strip())
                start = index + 1
        index += 1
    tail = value[start:].strip()
    if tail:
        parts.append(tail)
    return parts


def _declared_columns(body: str) -> list[str]:
    columns: list[str] = []
    for item in _split_top_level_csv(_strip_comments(body)):
        if not item or re.match(r"(?i)^CONSTRAINT\b", item):
            continue
        match = re.match(r"\[?([A-Za-z_][A-Za-z0-9_]*)\]?\s+", item)
        if match:
            columns.append(match.group(1))
    return columns


def _schema_columns(sql: str) -> dict[str, set[str]]:
    output: dict[str, set[str]] = {}
    for table in re.findall(r"CREATE\s+TABLE\s+dbo\.(\w+)", sql, re.IGNORECASE):
        output[table.casefold()] = {name.casefold() for name in _declared_columns(_table_body(sql, table))}
    return output


def _repository_schema_columns() -> dict[str, set[str]]:
    root = Path(__file__).resolve().parents[2]
    output: dict[str, set[str]] = {}
    for path in sorted((root / "sql").glob("00[1-7]_*.sql")):
        output.update(_schema_columns(path.read_text(encoding="utf-8")))
    return output


def _identifier_list(value: str) -> list[str]:
    return [re.sub(r"(?i)\s+(ASC|DESC)\s*$", "", item.strip()).strip("[]").casefold() for item in _split_top_level_csv(value)]


def _validate_table_constraints(
    table: str,
    body: str,
    catalog: dict[str, set[str]],
) -> list[str]:
    issues: list[str] = []
    local_columns = catalog.get(table.casefold(), set())
    for match in re.finditer(
        r"FOREIGN\s+KEY\s*\(([^)]*)\)\s+REFERENCES\s+dbo\.(\w+)\s*\(([^)]*)\)",
        body,
        re.IGNORECASE | re.DOTALL,
    ):
        local = _identifier_list(match.group(1))
        target_table = match.group(2).casefold()
        remote = _identifier_list(match.group(3))
        if len(local) != len(remote):
            issues.append(f"foreign key column-count mismatch in {table}: {match.group(0).strip()}")
        for column in local:
            if column not in local_columns:
                issues.append(f"foreign key in {table} references undeclared local column: {column}")
        if target_table not in catalog:
            issues.append(f"foreign key in {table} references unknown table: {target_table}")
        else:
            for column in remote:
                if column not in catalog[target_table]:
                    issues.append(f"foreign key in {table} references unknown column: {target_table}.{column}")
    for match in re.finditer(r"(?:PRIMARY\s+KEY(?:\s+CLUSTERED)?|UNIQUE)\s*\(([^)]*)\)", body, re.IGNORECASE | re.DOTALL):
        for column in _identifier_list(match.group(1)):
            if column not in local_columns:
                issues.append(f"key constraint in {table} references undeclared column: {column}")
    return issues


def _validate_persistence_columns(catalog: dict[str, set[str]]) -> list[str]:
    from src.intelligence.portfolio_persistence_v2 import TABLE_SPECS

    issues: list[str] = []
    for entity, spec in TABLE_SPECS.items():
        declared = catalog.get(spec.table.casefold(), set())
        required = {spec.id_column.casefold(), spec.key_column.casefold(), "material_sha256", *(value.casefold() for value in spec.columns)}
        for column in sorted(required - declared):
            issues.append(f"persistence entity {entity} references undeclared column: {spec.table}.{column}")
    return issues


def _validate_indexes(sql: str, catalog: dict[str, set[str]]) -> list[str]:
    issues: list[str] = []
    index_keys: list[tuple[str, str]] = []
    pattern = re.compile(
        r"CREATE\s+(?:UNIQUE\s+)?INDEX\s+(\w+)\s+ON\s+dbo\.(\w+)\s*\(([^)]*)\)(?:\s+INCLUDE\s*\(([^)]*)\))?",
        re.IGNORECASE | re.DOTALL,
    )
    for match in pattern.finditer(sql):
        name, table = match.group(1).casefold(), match.group(2).casefold()
        index_keys.append((table, name))
        if table not in catalog:
            issues.append(f"index {name} references unknown table: {table}")
            continue
        for column in _identifier_list(match.group(3)) + _identifier_list(match.group(4) or ""):
            if column and column not in catalog[table]:
                issues.append(f"index {name} references undeclared column: {table}.{column}")
    for key, count in Counter(index_keys).items():
        if count > 1:
            issues.append(f"duplicate index name on table {key[0]}: {key[1]}")
    return issues


def _validate_view_references(
    view: str,
    body: str,
    catalog: dict[str, set[str]],
) -> list[str]:
    issues: list[str] = []
    aliases = {
        alias.casefold(): table.casefold()
        for table, alias in re.findall(r"\b(?:FROM|JOIN)\s+dbo\.(\w+)\s+(?:AS\s+)?(\w+)", body, re.IGNORECASE)
    }
    for alias, column in re.findall(r"\b(\w+)\.(\w+)\b", body):
        table = aliases.get(alias.casefold())
        if table and table in catalog and column.casefold() not in catalog[table]:
            issues.append(f"view {view} references undeclared column: {table}.{column.casefold()}")
    return sorted(set(issues))


def _duplicate_view_outputs(body: str) -> list[str]:
    select_match = re.search(r"\bSELECT\b", body, re.IGNORECASE)
    if not select_match:
        return []
    start = select_match.end()
    depth = 0
    in_string = False
    end = None
    index = start
    while index < len(body):
        character = body[index]
        if character == "'":
            if in_string and index + 1 < len(body) and body[index + 1] == "'":
                index += 2
                continue
            in_string = not in_string
        elif not in_string:
            if character == "(": depth += 1
            elif character == ")": depth = max(0, depth - 1)
            elif depth == 0 and re.match(r"(?i)FROM\b", body[index:]):
                end = index
                break
        index += 1
    if end is None:
        return []
    names: list[str] = []
    for expression in _split_top_level_csv(body[start:end]):
        alias = re.search(r"(?i)\bAS\s+\[?(\w+)\]?\s*$", expression)
        if alias:
            names.append(alias.group(1).casefold())
            continue
        bare = re.fullmatch(r"\s*\w+\.\[?(\w+)\]?\s*", expression)
        if bare:
            names.append(bare.group(1).casefold())
            continue
        trailing = re.search(r"\)\s+\[?(\w+)\]?\s*$", expression)
        if trailing:
            names.append(trailing.group(1).casefold())
    return sorted(name for name, count in Counter(names).items() if count > 1)
