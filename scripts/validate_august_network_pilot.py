"""Read-only, aggregate-only validator for completed Bazaarvoice report 274808.

Supply the immutable original CSV and its independently recorded SHA256. The
validator never writes or copies review rows; only the requested JSON receipt
is saved. It deliberately does not infer syndicated originals or client August
coverage from destination observations.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import re
from collections import Counter, defaultdict
from datetime import date, datetime, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
UNIFIED = ROOT / "data/raw/unified_v2_integration/full_v2_2026-10-03"
NETWORK = ROOT / "data/raw/network_v2_integration/full_v3_2026-10-03"
BROWSER_RECEIPT = ROOT / "exports/monday_browser_qa_2026-10-03.json"
NETWORK_RECEIPT = ROOT / "exports/network_canonicalization_2026-10-03.json"
EXPECTED_FIELDS = (
    "Network Destination (Destination Instance)", "Product Name",
    "Review First Moderated Date", "Overall Rating", "Review Title",
    "Review Text", "Response Submission Date", "Response Text",
    "# Days To Respond", "Product ID", "UPC", "EAN", "Review ID",
    "Review Submission Date", "Response ID",
)
REQUESTED_START = "2026-08-01"
REQUESTED_END = "2026-08-31"


def sha256(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def sealed_csv(path: Path, manifest_path: Path, filename: str) -> tuple[list[dict[str, str]], str]:
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    raw = path.read_bytes()
    if sha256(raw) != manifest["files_sha256"][filename]:
        raise ValueError("existing sealed comparison CSV hash mismatch")
    reader = csv.DictReader(io.StringIO(raw.decode("utf-8-sig"), newline=""), strict=True)
    return list(reader), sha256(manifest_path.read_bytes())


def iso_day(value: str) -> date | None:
    if not value:
        return None
    if len(value) != 10 or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        raise ValueError("date is not an ISO YYYY-MM-DD day")
    return date.fromisoformat(value)


def response_day(value: str) -> date | None:
    """Response export uses an unzoned wall-clock timestamp, unlike review dates."""
    if not value:
        return None
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}", value):
        raise ValueError("response date is not YYYY-MM-DD HH:MM:SS")
    return datetime.strptime(value, "%Y-%m-%d %H:%M:%S").date()


def analyze(raw: bytes, expected_sha256: str, native_ids: set[str],
            prior_keys: set[tuple[str, str]],
            prior_rows: dict[tuple[str, str], dict[str, str]] | None = None) -> dict:
    if not re.fullmatch(r"[0-9a-f]{64}", expected_sha256):
        raise ValueError("expected SHA256 must be a 64-character lowercase hex digest")
    actual_sha = sha256(raw)
    if actual_sha != expected_sha256:
        raise ValueError("August source file differs from independently recorded SHA256")
    try:
        reader = csv.DictReader(io.StringIO(raw.decode("utf-8-sig"), newline=""), strict=True)
        header = reader.fieldnames or []
        records = list(reader)
    except (UnicodeDecodeError, csv.Error) as exc:
        raise ValueError("August source is not a valid UTF-8 CSV") from exc
    if len(header) != 15 or len(set(header)) != 15 or set(header) != set(EXPECTED_FIELDS):
        raise ValueError("August source header differs from report 274808's 15 selected fields")
    if not records or any(None in row or any(value is None for value in row.values()) for row in records):
        raise ValueError("August source has no rows or a malformed row width")

    destination_keys: Counter[tuple[str, str]] = Counter()
    id_destinations: dict[str, set[str]] = defaultdict(set)
    key_ratings: dict[tuple[str, str], set[int]] = defaultdict(set)
    destination_rows: Counter[str] = Counter()
    destination_products: set[tuple[str, str]] = set()
    ratings: Counter[int] = Counter()
    violations: Counter[str] = Counter()
    submission_days: list[date] = []
    outside_submission = 0
    response_rows = 0
    response_ids: Counter[tuple[str, str]] = Counter()
    overlapping_field_mismatches: Counter[str] = Counter()
    upc_rows = 0
    ean_rows = 0
    for row in records:
        destination = row["Network Destination (Destination Instance)"].strip()
        review_id = row["Review ID"].strip()
        if not destination or not review_id:
            violations["missing_destination_or_review_id"] += 1
            continue
        key = (destination, review_id)
        destination_keys[key] += 1
        id_destinations[review_id].add(destination)
        destination_rows[destination] += 1
        if prior_rows is not None and key in prior_rows:
            previous = prior_rows[key]
            for pilot_field, old_field in (
                ("Product ID", "source_product_id"),
                ("Product Name", "source_product_name"),
                ("Review Submission Date", "review_submission_date"),
                ("Review First Moderated Date", "review_first_moderated_date"),
                ("Overall Rating", "rating"),
                ("Review Title", "review_title"),
                ("Review Text", "review_text"),
            ):
                if row[pilot_field] != previous[old_field]:
                    overlapping_field_mismatches[pilot_field] += 1
        if row["Product ID"].strip():
            destination_products.add((destination, row["Product ID"].strip()))
        if row["UPC"].strip():
            upc_rows += 1
        if row["EAN"].strip():
            ean_rows += 1
        rating = row["Overall Rating"].strip()
        if rating not in {"1", "2", "3", "4", "5"}:
            violations["invalid_discrete_rating"] += 1
        else:
            value = int(rating)
            ratings[value] += 1
            key_ratings[key].add(value)
        parsed: dict[str, date | None] = {}
        for field in ("Review Submission Date", "Review First Moderated Date", "Response Submission Date"):
            value = row[field].strip()
            try:
                parsed[field] = response_day(value) if field == "Response Submission Date" else iso_day(value)
            except ValueError:
                violations["malformed_" + field.lower().replace(" ", "_")] += 1
                parsed[field] = None
        submitted = parsed["Review Submission Date"]
        moderated = parsed["Review First Moderated Date"]
        responded = parsed["Response Submission Date"]
        if submitted is None:
            violations["missing_or_invalid_review_submission_date"] += 1
        else:
            submission_days.append(submitted)
            if not (date.fromisoformat(REQUESTED_START) <= submitted <= date.fromisoformat(REQUESTED_END)):
                outside_submission += 1
        if submitted and moderated and moderated < submitted:
            violations["first_moderated_before_submission"] += 1
        if submitted and responded and responded < submitted:
            violations["response_before_review_submission"] += 1
        if row["Response ID"].strip() or responded or row["Response Text"].strip():
            response_rows += 1
        if row["Response ID"].strip() and not responded:
            violations["response_id_without_valid_response_date"] += 1
        if row["Response ID"].strip():
            response_ids[(destination, row["Response ID"].strip())] += 1
        days_to_respond = row["# Days To Respond"].strip()
        if days_to_respond and (not days_to_respond.isdecimal() or int(days_to_respond) < 0):
            violations["invalid_days_to_respond"] += 1
        if days_to_respond and not responded:
            violations["days_to_respond_without_valid_response_date"] += 1

    distinct_keys = set(destination_keys)
    pilot_ids = set(id_destinations)
    duplicated = {key for key, count in destination_keys.items() if count > 1}
    rating_conflicts = sum(len(values) > 1 for values in key_ratings.values())
    if rating_conflicts:
        violations["same_destination_review_id_conflicting_rating"] = rating_conflicts
    if duplicated:
        violations["duplicate_destination_review_id_keys"] = len(duplicated)
    duplicate_responses = sum(count > 1 for count in response_ids.values())
    if duplicate_responses:
        violations["duplicate_destination_response_id_keys"] = duplicate_responses
    if overlapping_field_mismatches:
        violations["existing_909_shared_field_mismatches"] = sum(overlapping_field_mismatches.values())
    status = "SOURCE_OBSERVED_REVIEW_REQUIRED"
    if len(records) >= 2000:
        status = "HOLD_POSSIBLE_2000_ROW_CAP"
    if violations:
        chronology_only = set(violations) <= {
            "first_moderated_before_submission", "response_before_review_submission"
        }
        status = "HOLD_SOURCE_CHRONOLOGY_REVIEW" if chronology_only else "HOLD_SCHEMA_DATE_OR_GRAIN_ANOMALY"
    return {
        "schema_version": 1,
        "artifact_role": "august_274808_network_source_validation_only",
        "report_id": 274808,
        "source_sha256": actual_sha,
        "header_sha256": sha256(json.dumps(header, ensure_ascii=False).encode("utf-8")),
        "header_fields": header,
        "selected_field_count": len(header),
        "report_filter": {"field": "Content publish date", "requested_start": REQUESTED_START,
                          "requested_end_inclusive": REQUESTED_END,
                          "per_review_publish_timestamp_available": False,
                          "source_timezone_verified": False},
        "response_submission_field_format": "YYYY-MM-DD HH:MM:SS without timezone",
        "source_row_count": len(records),
        "distinct_destination_review_id_keys": len(distinct_keys),
        "duplicate_destination_review_id_key_groups": len(duplicated),
        "duplicate_destination_review_id_extra_rows": sum(destination_keys[key] - 1 for key in duplicated),
        "distinct_review_id_strings": len(pilot_ids),
        "review_id_strings_at_multiple_destinations": sum(len(destinations) > 1 for destinations in id_destinations.values()),
        "native_4450_exact_id_string_intersection": len(pilot_ids & native_ids),
        "existing_909_destination_key_intersection": len(distinct_keys & prior_keys),
        "destination_keys_not_in_existing_909": len(distinct_keys - prior_keys),
        "existing_909_keys_not_in_pilot": len(prior_keys - distinct_keys),
        "existing_909_shared_field_mismatches": dict(sorted(overlapping_field_mismatches.items())),
        "destination_source_rows": dict(sorted(destination_rows.items())),
        "distinct_destination_product_keys": len(destination_products),
        "rows_with_upc": upc_rows,
        "rows_with_ean": ean_rows,
        "rows_with_response_evidence": response_rows,
        "duplicate_destination_response_id_key_groups": duplicate_responses,
        "raw_row_rating_buckets": {str(star): ratings[star] for star in range(1, 6)},
        "review_submission_date_min": min(submission_days).isoformat() if submission_days else None,
        "review_submission_date_max": max(submission_days).isoformat() if submission_days else None,
        "submission_dates_outside_requested_content_publish_window": outside_submission,
        "submission_dates_within_requested_content_publish_window": len(submission_days) - outside_submission,
        "validation_violations": dict(sorted(violations.items())),
        "comparators": {"previous_sealed_network_destination_observations": len(prior_keys),
                        "connections_august_ui_date_range_entries": 514,
                        "prior_network_content_publish_filter_observations": 516,
                        "all_three_date_surfaces_comparable": False},
        "status": status,
        "approved_canonical_review_additions": 0,
        "cross_source_identity_approved": False,
        "production_write_executed": False,
        "raw_review_ids_or_text_in_output": False,
    }


def validate_source(path: Path, expected_sha256: str) -> dict:
    native_file = UNIFIED / "CanonicalReview.csv"
    existing_file = NETWORK / "NetworkReviewExplorer.csv"
    native, native_manifest_sha = sealed_csv(native_file, UNIFIED / "manifest.json", native_file.name)
    existing, network_manifest_sha = sealed_csv(existing_file, NETWORK / "manifest.json", existing_file.name)
    if len(native) != 4450 or len(existing) != 909:
        raise ValueError("sealed comparison population changed")
    browser_raw = BROWSER_RECEIPT.read_bytes()
    network_receipt_raw = NETWORK_RECEIPT.read_bytes()
    browser = json.loads(browser_raw)
    network_receipt = json.loads(network_receipt_raw)
    if browser["connections"]["august_displayed_entries"]["all"] != 514:
        raise ValueError("Connections August comparator changed")
    if network_receipt["AUGUST_2026"]["network_report_content_publish_filter_observations"]["total"] != 516:
        raise ValueError("prior network publish-filter comparator changed")
    existing_by_key = {(row["destination_instance"].strip(), row["external_review_id"].strip()): row
                       for row in existing}
    if len(existing_by_key) != len(existing):
        raise ValueError("existing network comparator has duplicate destination review keys")
    result = analyze(path.read_bytes(), expected_sha256,
                     {row["external_review_id"].strip() for row in native},
                     set(existing_by_key), existing_by_key)
    result["comparison_manifest_sha256"] = {"unified_native": native_manifest_sha,
                                            "network_909": network_manifest_sha}
    result["comparison_aggregate_receipt_sha256"] = {
        "connections_august_ui": sha256(browser_raw),
        "prior_network_publish_filter": sha256(network_receipt_raw),
    }
    result["observed_at_utc"] = datetime.now(timezone.utc).isoformat()
    return result


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source-csv", type=Path, required=True)
    parser.add_argument("--source-sha256", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        raise ValueError("output receipt already exists; use a new path for a new source")
    result = validate_source(args.source_csv, args.source_sha256)
    args.output.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({"status": result["status"], "source_rows": result["source_row_count"],
                      "receipt": str(args.output)}))


if __name__ == "__main__":
    main()
