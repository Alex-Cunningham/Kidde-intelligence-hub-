"""Run-specific contracts for weekly evidence processing."""
from __future__ import annotations

from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class WeeklySourceProcessingContract:
    schema_version: str
    run_id: str
    source_key: str
    source_name: str
    batch_key: str
    batch_name: str
    target_manifest_path: str
    target_manifest_sha256: str
    target_manifest_content_sha256: str
    capture_root: str
    collection_report_path: str
    checkpoint_path: str
    raw_evidence_root: str
    governed_evidence_root: str
    governed_batch_path: str
    transformation_report_path: str
    intelligence_output_path: str
    persistence_preflight_path: str
    review_authorization_path: str
    v2_authorization_path: str
    power_bi_handoff_path: str
    adapter_key: str
    parser_version: str
    evidence_schema_version: str
    synthetic_review_namespace: str | None
    target_count: int
    max_pages_per_target: int
    max_pages: int
    max_raw_reviews: int
    previous_review_identity_count: int
    previous_review_baseline_sha256: str

    @property
    def report_path(self) -> Path:
        return Path(self.collection_report_path)

    @property
    def checkpoint(self) -> Path:
        return Path(self.checkpoint_path)

    @property
    def manifest_path(self) -> Path:
        return Path(self.target_manifest_path)

    @property
    def import_root(self) -> Path:
        return Path(self.governed_evidence_root)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, value: dict[str, Any]) -> "WeeklySourceProcessingContract":
        return cls(**{name: value[name] for name in cls.__dataclass_fields__})
