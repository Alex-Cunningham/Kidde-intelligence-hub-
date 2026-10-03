"""Offline, append-free staging of supported Bazaarvoice CSV exports.

No database, network, or production import is performed here. A run directory is
created once; its input bytes and output hashes are recorded for later verification.
"""
from __future__ import annotations

import csv
import hashlib
import json
import re
import shutil
from collections import Counter, defaultdict
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path

REQUIRED = {"Review ID", "Review Submission Date", "Review First Moderated Date",
            "Overall Rating", "Product ID"}
DESTINATION = "Network Destination (Destination Instance)"
BENCHMARK_LABELS = {"Home Depot US", "Walmart", "Costco US", "Home Depot CA",
                    "Costco CA", "Kidde.com", "Target", "Amazon"}


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def write_json(path: Path, value: object) -> None:
    path.write_text(json.dumps(value, sort_keys=True, indent=2, ensure_ascii=False) + "\n",
                    encoding="utf-8")


def write_jsonl(path: Path, rows: list[dict]) -> None:
    with path.open("w", encoding="utf-8") as stream:
        for row in rows:
            stream.write(json.dumps(row, sort_keys=True, ensure_ascii=False) + "\n")


def csv_rows(path: Path) -> tuple[list[str], list[dict[str, str]]]:
    with path.open("r", encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        headers = reader.fieldnames or []
        if not headers or len(headers) != len(set(headers)) or None in headers:
            raise ValueError(f"invalid or duplicate CSV headers: {path.name}")
        rows = list(reader)
    if any(None in row for row in rows):
        raise ValueError(f"CSV row has more columns than header: {path.name}")
    return headers, rows


def observed_date(raw: str) -> str | None:
    """Validate the entire supported source value, preserving its displayed date.

    Supports YYYY-MM-DD or a full HH:MM:SS timestamp, optional microseconds,
    and optional Z/HH:MM offset. No timezone is inferred or converted.
    """
    raw = raw.strip()
    date_part = r"\d{4}-\d{2}-\d{2}"
    time_part = r"(?:[01]\d|2[0-3]):[0-5]\d:[0-5]\d(?:\.\d{1,6})?"
    offset = r"(?:Z|[+-](?:[01]\d|2[0-3]):[0-5]\d)?"
    try:
        if re.fullmatch(date_part, raw):
            return date.fromisoformat(raw).isoformat()
        if re.fullmatch(date_part + r"[ T]" + time_part + offset, raw):
            return datetime.fromisoformat(raw.replace("Z", "+00:00")).date().isoformat()
    except ValueError:
        return None
    return None


def _row_hash(row: dict[str, str]) -> str:
    material = json.dumps(row, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(material.encode("utf-8")).hexdigest()


def _catalog(rows: list[dict[str, str]]) -> dict[str, list[dict[str, str]]]:
    by_id: dict[str, list[dict[str, str]]] = defaultdict(list)
    for row in rows:
        product_id = row.get("Product ID", "").strip()
        if product_id:
            by_id[product_id].append(row)
    return by_id


def _safe_label(value: str) -> str:
    if not re.fullmatch(r"[A-Za-z0-9_.-]+", value):
        raise ValueError("run_id must contain only letters, digits, dot, underscore or dash")
    return value


def stage(*, native_paths: list[Path], network_paths: list[Path], catalog_path: Path,
          output_root: Path, run_id: str, expected_network_chunks: list[str] | None = None,
          benchmark_path: Path | None = None) -> dict:
    """Create one sealed local run. Existing runs are never overwritten or appended."""
    _safe_label(run_id)
    if not native_paths and not network_paths:
        raise ValueError("at least one review CSV is required")
    inputs = [("catalog", catalog_path)] + [("native", p) for p in native_paths] + [
        ("network", p) for p in network_paths]
    if len({p.resolve() for _, p in inputs}) != len(inputs):
        raise ValueError("each input path may be supplied only once")
    parsed = []
    for kind, path in inputs:
        headers, rows = csv_rows(path)
        needed = {"Product ID"} if kind == "catalog" else REQUIRED | ({DESTINATION} if kind == "network" else set())
        missing = sorted(needed - set(headers))
        if missing:
            raise ValueError(f"{path.name} missing required columns: {missing}")
        parsed.append((kind, path, headers, rows))
    benchmark = None
    if benchmark_path:
        benchmark = json.loads(benchmark_path.read_text(encoding="utf-8"))
        if set(benchmark["retailers"]) != BENCHMARK_LABELS or sum(benchmark["retailers"].values()) != benchmark["total"]:
            raise ValueError("invalid August benchmark")
    destination = output_root / run_id
    destination.mkdir(parents=True, exist_ok=False)
    try:
        raw_dir = destination / "raw"
        raw_dir.mkdir()
        evidence = []
        for index, (kind, path, headers, rows) in enumerate(parsed):
            input_hash = sha256(path)
            stored = raw_dir / f"{index:03d}_{kind}_{input_hash[:16]}.csv"
            shutil.copyfile(path, stored)
            if sha256(stored) != input_hash:
                raise ValueError("input changed during copy")
            stored.chmod(0o444)
            evidence.append({"kind": kind, "original_filename": path.name, "stored_path": str(stored.relative_to(destination)),
                             "sha256": input_hash, "row_count": len(rows), "headers": headers})
        catalog = _catalog(parsed[0][3])
        accepted: list[dict] = []
        quarantine: list[dict] = []
        seen: dict[tuple[str, str, str], str] = {}
        status = Counter()
        for evidence_item, (kind, _, _, rows) in zip(evidence, parsed):
            if kind == "catalog":
                continue
            for number, row in enumerate(rows, start=2):
                review_id = row.get("Review ID", "").strip()
                product_id = row.get("Product ID", "").strip()
                submission = observed_date(row.get("Review Submission Date", ""))
                moderation = observed_date(row.get("Review First Moderated Date", ""))
                destination_instance = row.get(DESTINATION, "").strip() if kind == "network" else "kidde_native"
                key = (kind, destination_instance, review_id)
                row_hash = _row_hash(row)
                problems = []
                if not review_id: problems.append("missing_review_id")
                if not product_id: problems.append("missing_product_id")
                if not submission: problems.append("missing_or_invalid_submission_date")
                if kind == "network" and not destination_instance: problems.append("missing_destination")
                if row.get("Review First Moderated Date", "").strip() and not moderation:
                    problems.append("invalid_moderation_date")
                try:
                    rating = Decimal(row.get("Overall Rating", "").strip())
                    if not rating.is_finite() or not 1 <= rating <= 5:
                        problems.append("invalid_rating")
                    elif rating != rating.to_integral_value():
                        problems.append("noninteger_rating")
                except InvalidOperation:
                    problems.append("invalid_rating")
                if review_id and key in seen:
                    problems.append("duplicate_observation" if seen[key] == row_hash else "conflicting_review_identity")
                if review_id and key not in seen:
                    seen[key] = row_hash
                matches = catalog.get(product_id, []) if kind == "native" else []
                join_state = ("exact_catalog_product_id" if len(matches) == 1 else
                              "ambiguous_catalog_product_id" if matches else
                              "catalog_product_id_unmatched") if kind == "native" else "network_product_id_unmapped"
                if kind == "native" and join_state != "exact_catalog_product_id":
                    problems.append(join_state)
                record = {"source_kind": kind, "destination_instance": destination_instance,
                          "review_id": review_id, "source_product_id": product_id,
                          "review_submission_raw": row.get("Review Submission Date", ""),
                          "review_submission_date": submission,
                          "review_first_moderated_raw": row.get("Review First Moderated Date", ""),
                          "review_first_moderated_date": moderation,
                          "catalog_join_state": join_state,
                          "catalog_product_id": product_id if join_state == "exact_catalog_product_id" else None,
                          "rating_raw": row.get("Overall Rating", ""),
                          "raw_evidence_path": evidence_item["stored_path"], "raw_file_sha256": evidence_item["sha256"],
                          "csv_line": number, "record_sha256": row_hash,
                          "quarantine_reasons": problems}
                if problems:
                    quarantine.append(record)
                    status.update(problems)
                else:
                    accepted.append(record)
        write_jsonl(destination / "staged.jsonl", accepted)
        write_jsonl(destination / "quarantine.jsonl", quarantine)
        network_present = bool(network_paths)
        native_august = sum(r["review_submission_date"] is not None and
                            "2026-08-01" <= r["review_submission_date"] < "2026-09-01"
                            for r in accepted if r["source_kind"] == "native")
        network_august = Counter(r["destination_instance"] for r in accepted
                                 if r["source_kind"] == "network" and r["review_submission_date"] and
                                 "2026-08-01" <= r["review_submission_date"] < "2026-09-01")
        reconciliation = {"date_basis": "Review Submission Date (source-observed; benchmark equivalence unapproved)",
                          "native_august_distinct": native_august,
                          "network_august_by_destination": dict(sorted(network_august.items())),
                          "network_files_supplied": len(network_paths),
                          "network_coverage_state": "partial_unverified" if network_present else "missing",
                          "expected_network_chunks": expected_network_chunks or [],
                          "missing_expected_network_chunks": sorted(set(expected_network_chunks or []) - {p.name for p in network_paths}),
                          "client_benchmark_total": benchmark["total"] if benchmark else None,
                          "client_benchmark_reconciled": False,
                          "reason": "Source scope, destination crosswalk, completeness and benchmark date meaning are unverified."}
        write_json(destination / "august_reconciliation.json", reconciliation)
        manifest = {"schema_version": 1, "run_id": run_id, "state": "offline_staged_only",
                    "raw_evidence": evidence, "staged_rows": len(accepted), "quarantined_rows": len(quarantine),
                    "quarantine_reason_counts": dict(sorted(status.items())),
                    "outputs_sha256": {name: sha256(destination / name) for name in
                                       ("staged.jsonl", "quarantine.jsonl", "august_reconciliation.json")}}
        write_json(destination / "manifest.json", manifest)
        (destination / "manifest.sha256").write_text(sha256(destination / "manifest.json") + "\n", encoding="ascii")
        for name in ("staged.jsonl", "quarantine.jsonl", "august_reconciliation.json",
                     "manifest.json", "manifest.sha256"):
            (destination / name).chmod(0o444)
        return manifest
    except BaseException:
        shutil.rmtree(destination)
        raise


def verify(run_dir: Path) -> bool:
    if sha256(run_dir / "manifest.json") != (run_dir / "manifest.sha256").read_text(encoding="ascii").strip():
        return False
    manifest = json.loads((run_dir / "manifest.json").read_text(encoding="utf-8"))
    for item in manifest["raw_evidence"]:
        if sha256(run_dir / item["stored_path"]) != item["sha256"]:
            return False
    return all(sha256(run_dir / name) == expected for name, expected in manifest["outputs_sha256"].items())
