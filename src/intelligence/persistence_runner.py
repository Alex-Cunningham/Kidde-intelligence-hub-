from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any

from config.settings import Settings
from src.database.connection import AzureSqlConnectionFactory
from src.intelligence.identity_resolution import BackendV1IdentityResolver
from src.intelligence.persistence import (
    BackendV1AnalysisPersistenceService,
    PersistencePlan,
    PersistenceSummary,
    validate_persistence_manifest,
)
from src.intelligence.validation import DATASET_ORIGIN, validate_dataset_scope


@dataclass(frozen=True)
class PersistenceRunResult:
    identity_summary: dict[str, Any]
    persistence_plan: dict[str, Any]
    persistence_summary: dict[str, Any] | None
    validation: dict[str, Any] | None
    committed: bool


class BackendV1PersistenceRunner:
    """Own the single transaction for preflight, persistence, validation, and commit."""

    def __init__(
        self,
        settings: Settings,
        *,
        connection_factory: Any | None = None,
        identity_resolver: BackendV1IdentityResolver | None = None,
        persistence_service: BackendV1AnalysisPersistenceService | None = None,
        validator: Any = validate_dataset_scope,
    ) -> None:
        self.settings = settings
        self.connection_factory = connection_factory or AzureSqlConnectionFactory(settings)
        self.identity_resolver = identity_resolver or BackendV1IdentityResolver()
        self.persistence_service = persistence_service or BackendV1AnalysisPersistenceService()
        self.validator = validator

    def read_only_preflight(
        self, output: dict[str, Any], *, dataset_origin: str = DATASET_ORIGIN
    ) -> PersistenceRunResult:
        validate_persistence_manifest(output)
        with self.connection_factory.connect() as connection:
            try:
                cursor = connection.cursor()
                resolution = self.identity_resolver.resolve(
                    cursor, output, dataset_origin=dataset_origin
                )
                plan = self._plan_if_resolved(cursor, output, resolution, lock=False)
                return PersistenceRunResult(
                    identity_summary=resolution.summary(),
                    persistence_plan=plan.summary() if plan else _unresolved_plan(),
                    persistence_summary=None,
                    validation=None,
                    committed=False,
                )
            finally:
                connection.rollback()

    def persist(
        self, output: dict[str, Any], *, dataset_origin: str = DATASET_ORIGIN
    ) -> PersistenceRunResult:
        if not self.settings.allow_azure_sql_writes:
            raise PermissionError(
                "Azure SQL writes are disabled; --write-db also requires ALLOW_AZURE_SQL_WRITES=true"
            )
        validate_persistence_manifest(output)
        with self.connection_factory.connect() as connection:
            try:
                cursor = connection.cursor()
                resolution = self.identity_resolver.resolve(
                    cursor, output, dataset_origin=dataset_origin
                )
                if not resolution.valid or resolution.identities is None:
                    raise RuntimeError(
                        f"dataset identity resolution failed: {resolution.summary()}"
                    )
                plan = self.persistence_service.plan(
                    cursor, output, resolution.identities, lock=True
                )
                if not plan.valid:
                    raise RuntimeError(
                        f"intelligence persistence conflicts: {list(plan.conflicts)}"
                    )
                summary = self.persistence_service.persist(
                    cursor,
                    output,
                    resolution.identities,
                    expected_plan=plan,
                )
                validation = self.validator(
                    cursor, output, dataset_origin=dataset_origin
                )
                if not validation.get("validation_passed"):
                    raise RuntimeError(
                        f"dataset-scoped post-write validation failed: {validation}"
                    )
                connection.commit()
                return PersistenceRunResult(
                    identity_summary=resolution.summary(),
                    persistence_plan=plan.summary(),
                    persistence_summary=asdict(summary),
                    validation=validation,
                    committed=True,
                )
            except Exception:
                connection.rollback()
                raise

    def _plan_if_resolved(
        self, cursor: Any, output: dict[str, Any], resolution: Any, *, lock: bool
    ) -> PersistencePlan | None:
        if not resolution.valid or resolution.identities is None:
            return None
        return self.persistence_service.plan(
            cursor, output, resolution.identities, lock=lock
        )


def _unresolved_plan() -> dict[str, Any]:
    return {
        "expected_creates": {},
        "expected_reuses": {},
        "conflicts": ["persistence plan withheld until every identity resolves"],
        "persistence_plan_valid": False,
    }
