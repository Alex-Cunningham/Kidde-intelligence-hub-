from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from src.collectors.kidde_discovery import normalize_kidde_product_url


CHECKPOINT_SCHEMA_VERSION = 1


@dataclass(frozen=True)
class ManifestIdentity:
    sha256: str
    schema_version: int | None
    generated_at: str | None
    catalog_size: int
    path: str

    def as_dict(self) -> dict[str, Any]:
        return {
            "sha256": self.sha256,
            "manifest_schema_version": self.schema_version,
            "generated_at": self.generated_at,
            "catalog_size": self.catalog_size,
            "path": self.path,
        }


@dataclass(frozen=True)
class ManifestRecord:
    offset: int
    url: str | None
    model_number: str | None
    manufacturer_sku: str | None
    product_title: str | None
    manual_review: bool
    rejection_reason: str | None

    @property
    def eligible(self) -> bool:
        return self.rejection_reason is None and self.url is not None


@dataclass(frozen=True)
class ManifestCatalog:
    identity: ManifestIdentity
    records: tuple[ManifestRecord, ...]


@dataclass(frozen=True)
class BatchSelection:
    catalog_size: int
    start_offset: int
    end_offset: int
    batch_size: int
    max_products: int | None
    records: tuple[ManifestRecord, ...]


def load_kidde_manifest(path: Path) -> ManifestCatalog:
    raw = path.read_bytes()
    payload = json.loads(raw)
    if not isinstance(payload, dict) or not isinstance(payload.get("products"), list):
        raise ValueError("manifest must be a JSON object containing a products array")
    source_records = payload["products"]
    records: list[ManifestRecord] = []
    seen_urls: set[str] = set()
    for offset, item in enumerate(source_records):
        rejection: str | None = None
        url: str | None = None
        if not isinstance(item, dict):
            rejection = "manifest product entry is not an object"
            item = {}
        raw_url = item.get("url")
        if rejection is None:
            try:
                url = normalize_kidde_product_url(raw_url)
            except (TypeError, ValueError) as exc:
                rejection = f"invalid Kidde product URL: {exc}"
        if rejection is None and url in seen_urls:
            rejection = "duplicate normalized URL in manifest"
        if url:
            seen_urls.add(url)
        if rejection is None and item.get("observation_status") != "observed":
            rejection = f"manifest status is {item.get('observation_status') or 'missing'}"
        if rejection is None and item.get("parse_status") != "success":
            rejection = f"manifest parse status is {item.get('parse_status') or 'missing'}"
        records.append(
            ManifestRecord(
                offset=offset,
                url=url,
                model_number=_optional_text(item.get("model_number")),
                manufacturer_sku=_optional_text(item.get("manufacturer_sku")),
                product_title=_optional_text(item.get("product_title")),
                manual_review=item.get("manual_review") is True,
                rejection_reason=rejection,
            )
        )
    identity = ManifestIdentity(
        sha256=hashlib.sha256(raw).hexdigest(),
        schema_version=(
            int(payload["schema_version"])
            if isinstance(payload.get("schema_version"), int)
            else None
        ),
        generated_at=_optional_text(payload.get("generated_at")),
        catalog_size=len(records),
        path=str(path),
    )
    return ManifestCatalog(identity=identity, records=tuple(records))


def select_manifest_batch(
    catalog: ManifestCatalog,
    start_offset: int,
    batch_size: int,
    max_products: int | None = None,
) -> BatchSelection:
    if start_offset < 0:
        raise ValueError("start_offset must be zero or greater")
    if batch_size < 1:
        raise ValueError("batch_size must be at least 1")
    if max_products is not None and max_products < 1:
        raise ValueError("max_products must be at least 1")
    limit = min(batch_size, max_products) if max_products is not None else batch_size
    end_offset = min(start_offset + limit, len(catalog.records))
    records = catalog.records[start_offset:end_offset]
    return BatchSelection(
        catalog_size=len(catalog.records),
        start_offset=start_offset,
        end_offset=end_offset,
        batch_size=batch_size,
        max_products=max_products,
        records=records,
    )


class CatalogCheckpoint:
    def __init__(
        self,
        path: Path,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self.path = path
        self.clock = clock or (lambda: datetime.now(timezone.utc))
        self.payload = self._load()

    def _load(self) -> dict[str, Any]:
        if not self.path.exists():
            return {"schema_version": CHECKPOINT_SCHEMA_VERSION, "manifests": {}}
        payload = json.loads(self.path.read_text(encoding="utf-8"))
        if (
            not isinstance(payload, dict)
            or payload.get("schema_version") != CHECKPOINT_SCHEMA_VERSION
            or not isinstance(payload.get("manifests"), dict)
        ):
            raise ValueError(f"{self.path} is not a supported catalog checkpoint")
        return payload

    def has_manifest(self, identity: ManifestIdentity) -> bool:
        return identity.sha256 in self.payload["manifests"]

    def successful_urls(self, identity: ManifestIdentity) -> set[str]:
        manifest = self.payload["manifests"].get(identity.sha256, {})
        records = manifest.get("records", {}) if isinstance(manifest, dict) else {}
        if not isinstance(records, dict):
            return set()
        return {
            url
            for url, item in records.items()
            if isinstance(item, dict) and item.get("status") == "succeeded"
        }

    def record(
        self,
        identity: ManifestIdentity,
        url: str,
        status: str,
        model_number: str | None = None,
        manufacturer_sku: str | None = None,
        collection_run_id: int | None = None,
        manual_review_action: str | None = None,
    ) -> None:
        if status not in {"succeeded", "failed"}:
            raise ValueError("checkpoint status must be succeeded or failed")
        manifests = self.payload["manifests"]
        manifest = manifests.setdefault(
            identity.sha256,
            {"identity": identity.as_dict(), "records": {}},
        )
        manifest["records"][url] = {
            "url": url,
            "model_number": model_number,
            "manufacturer_sku": manufacturer_sku,
            "status": status,
            "processed_at": self.clock()
            .astimezone(timezone.utc)
            .isoformat()
            .replace("+00:00", "Z"),
            "collection_run_id": collection_run_id,
            "manual_review_action": manual_review_action,
        }
        self._save()

    def reset(self) -> None:
        self.payload = {"schema_version": CHECKPOINT_SCHEMA_VERSION, "manifests": {}}
        self._save()

    def _save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_suffix(self.path.suffix + ".tmp")
        temporary.write_text(
            json.dumps(self.payload, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        temporary.replace(self.path)


def build_preflight_report(
    catalog: ManifestCatalog,
    selection: BatchSelection,
    checkpoint: CatalogCheckpoint,
    ignore_checkpoint: bool,
    write_requested: bool,
    environment_writes_enabled: bool,
) -> dict[str, Any]:
    completed = set() if ignore_checkpoint else checkpoint.successful_urls(catalog.identity)
    selected_urls = {record.url for record in selection.records if record.url}
    checkpointed = selected_urls & completed
    eligible = [record for record in selection.records if record.eligible]
    attempted = [record for record in eligible if record.url not in completed]
    rejected = [record for record in selection.records if not record.eligible]
    writes_enabled = write_requested and environment_writes_enabled
    return {
        "mode": "azure_write" if write_requested else "dry_run",
        "manifest": catalog.identity.as_dict(),
        "selection": {
            "catalog_size": selection.catalog_size,
            "requested_batch_size": selection.batch_size,
            "requested_max_products": selection.max_products,
            "start_offset": selection.start_offset,
            "end_offset": selection.end_offset,
            "selected_records": len(selection.records),
            "already_checkpointed": len(checkpointed),
            "would_attempt": len(attempted),
            "requiring_manual_review": sum(record.manual_review for record in attempted),
            "invalid_or_rejected": len(rejected),
            "rejections": [
                {"offset": record.offset, "url": record.url, "reason": record.rejection_reason}
                for record in rejected
            ],
        },
        "checkpoint": {
            "path": str(checkpoint.path),
            "manifest_identity_matched": checkpoint.has_manifest(catalog.identity),
            "ignored": ignore_checkpoint,
        },
        "safety": {
            "write_requested": write_requested,
            "environment_writes_enabled": environment_writes_enabled,
            "writes_enabled": writes_enabled,
            "azure_would_be_contacted": writes_enabled and bool(attempted),
            "azure_contacted_during_preflight": False,
        },
        "attempt_urls": [record.url for record in attempted],
    }


def _optional_text(value: Any) -> str | None:
    if value is None:
        return None
    rendered = str(value).strip()
    return rendered or None
