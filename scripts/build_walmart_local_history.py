#!/usr/bin/env python3
"""Create or verify a metadata-only, offline Walmart review history slice."""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections import Counter
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
START = date(2024, 1, 1)


def digest(blob: bytes) -> str:
    return hashlib.sha256(blob).hexdigest()


def json_bytes(value: object) -> bytes:
    return (json.dumps(value, sort_keys=True, ensure_ascii=False, indent=2) + "\n").encode()


def row_bytes(value: object) -> bytes:
    return (json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":")) + "\n").encode()


def require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


def exact_star(value: object, label: str) -> int:
    try:
        number = Decimal(str(value))
    except (InvalidOperation, ValueError):
        raise ValueError(f"unsupported {label} rating") from None
    require(number.is_finite() and number == number.to_integral_value() and 1 <= number <= 5,
            f"unsupported {label} rating")
    return int(number)


def rating_summary(rows: list[dict]) -> dict:
    stars = {str(star): sum(row["rating"] == star for row in rows) for star in range(1, 6)}
    return {"observed_rows_in_local_slice": len(rows),
            "average_rating": round(sum(row["rating"] for row in rows) / len(rows), 4) if rows else None,
            "star_buckets": stars}


def verified_source_record(review: dict, root: Path, page_hashes: dict[Path, str]) -> tuple[Path, dict]:
    """Bind one batch review to an intact raw page and its exact native ID/date/rating."""
    page_path = Path(review["raw_evidence_reference"])
    require(page_path.is_relative_to(root / "data/raw/walmart"), "raw page outside Walmart evidence root")
    expected = review["raw_evidence"]["evidence_sha256"]
    actual = page_hashes.setdefault(page_path, digest(page_path.read_bytes()))
    require(actual == expected, f"raw page hash mismatch: {page_path.name}")
    page = json.loads(page_path.read_text())
    raw_reviews = page["props"]["pageProps"]["initialData"]["data"]["reviews"]["customerReviews"]
    matches = [item for item in raw_reviews if str(item.get("reviewId")) == str(review["external_review_id"])]
    require(len(matches) == 1, "native review ID missing or duplicated in referenced page")
    raw = matches[0]
    raw_day = datetime.strptime(str(raw["reviewSubmissionTime"]), "%m/%d/%Y").date()
    require(raw_day == date.fromisoformat(review["review_date"]), "source submission date differs from batch")
    require(exact_star(raw["rating"], "source") == exact_star(review["rating"], "batch"),
            "source rating differs from batch")
    return page_path.relative_to(root), raw


def build(spec_path: Path, as_of: date, output_dir: Path) -> tuple[bytes, bytes, bytes]:
    require(as_of >= START, "as_of precedes historical start")
    from src.models.portfolio import GovernedReviewBatchContract
    root = ROOT
    spec_bytes = spec_path.read_bytes()
    spec = json.loads(spec_bytes)
    require(spec["schema_version"] == 1 and spec["source_namespace"] == "Walmart", "unsupported source spec")
    all_rows: list[dict] = []
    seen: set[tuple[str, str]] = set()
    page_hashes: dict[Path, str] = {}
    source_summaries: list[dict] = []
    for source in spec["sources"]:
        rel = source["path"]
        batch_path = root / rel
        batch_bytes = batch_path.read_bytes()
        require(digest(batch_bytes) == source["expected_file_sha256"], f"batch file hash mismatch: {rel}")
        original = json.loads(batch_bytes)
        validation = json.loads((root / source["validation_path"]).read_text())
        normalized = json.loads(batch_bytes)
        if source["legacy_computed_fields"]:
            require(normalized.pop("content_sha256") == source["expected_content_sha256"], "legacy content hash mismatch")
            for review in normalized["reviews"]:
                for identifier in review["sku_identifiers"]:
                    identifier.pop("normalized_value", None)
            require(validation["validation_passed"] and
                    validation["v2_contract"]["content_sha256"] == source["expected_content_sha256"],
                    "saved legacy validation mismatch")
        else:
            require(validation["validation_passed"] and
                    validation["batch_content_sha256"] == source["expected_content_sha256"],
                    "saved postflight mismatch")
        contract = GovernedReviewBatchContract.model_validate(normalized)
        require(contract.source_name == "Walmart" and contract.content_sha256 == source["expected_content_sha256"],
                "batch source or content hash mismatch")
        local_page_paths: set[Path] = set()
        local_count = 0
        for index, review in enumerate(original["reviews"]):
            external_id = str(review["external_review_id"])
            require(bool(external_id), "missing native review ID")
            native_key = ("Walmart", external_id)
            require(native_key not in seen, "cross-batch native review ID conflict or duplicate")
            seen.add(native_key)
            day = date.fromisoformat(review["review_date"])
            rating = exact_star(review["rating"], "batch")
            require(Decimal(str(review["rating_scale"])) == 5, "unsupported rating scale")
            page_rel, raw_review = verified_source_record(review, root, page_hashes)
            local_page_paths.add(page_rel)
            within_window = START <= day <= as_of
            local_count += within_window
            row = {"source_name": "Walmart", "review_namespace": "Walmart",
                   "identity_sha256": digest(("Walmart\0" + external_id).encode()),
                   "source_batch_kind": source["kind"], "source_batch_path": rel,
                   "source_batch_file_sha256": source["expected_file_sha256"],
                   "source_batch_content_sha256": source["expected_content_sha256"],
                   "source_record_index_zero_based": index, "source_review_date": day.isoformat(),
                   "source_date_field": "reviewSubmissionTime", "source_date_timezone": "UNVERIFIED",
                   "rating": rating, "rating_scale": 5, "brand_name": review["brand_name"],
                   "mapping_status": review["mapping_status"],
                   "canonical_product_sku_id": review["canonical_product_sku_id"] if review["mapping_status"] == "exact" else None,
                   "syndication_status": review["raw_evidence"].get("syndication_status"),
                   "evidence_relative_path": str(page_rel), "evidence_sha256": review["raw_evidence"]["evidence_sha256"],
                   "raw_review_record_sha256": digest(row_bytes(raw_review).rstrip(b"\n")),
                   "source_batch_record_sha256": digest(row_bytes(review).rstrip(b"\n")),
                   "within_serving_window": within_window}
            all_rows.append(row)
        source_summaries.append({"kind": source["kind"], "path": rel,
                                 "file_sha256": source["expected_file_sha256"],
                                 "content_sha256": source["expected_content_sha256"],
                                 "validation_path": source["validation_path"],
                                 "rows": len(original["reviews"]), "serving_window_rows": local_count,
                                 "raw_pages_verified": len(local_page_paths),
                                 "production_status": source["production_status"]})
    all_rows.sort(key=lambda row: (row["source_review_date"], row["identity_sha256"]))
    serving_rows = [row for row in all_rows if row["within_serving_window"]]
    all_bytes = b"".join(row_bytes(row) for row in all_rows)
    serving_bytes = b"".join(row_bytes(row) for row in serving_rows)
    months = Counter(row["source_review_date"][:7] for row in serving_rows)
    calendar_months = []
    year, month = START.year, START.month
    while (year, month) <= (as_of.year, as_of.month):
        calendar_months.append(f"{year:04d}-{month:02d}")
        month += 1
        if month == 13:
            year, month = year + 1, 1
    period_metrics = {
        "before_2024_09_01": {"start_inclusive": START.isoformat(),
                               "end_exclusive": "2024-09-01",
                               **rating_summary([row for row in serving_rows if row["source_review_date"] < "2024-09-01"])},
        "from_2024_09_01": {"start_inclusive": "2024-09-01",
                              "end_exclusive": (as_of + timedelta(days=1)).isoformat(),
                              **rating_summary([row for row in serving_rows if row["source_review_date"] >= "2024-09-01"])}}
    monthly_metrics = {month: rating_summary([row for row in serving_rows
                                               if row["source_review_date"].startswith(month)])
                       for month in calendar_months}
    excluded = spec["excluded_source"]
    excluded_batch = json.loads((root / excluded["path"]).read_text())
    mismatches: dict[str, dict] = {}
    for review in excluded_batch["reviews"]:
        page = Path(review["raw_evidence_reference"])
        expected = review["raw_evidence"]["evidence_sha256"]
        actual = digest(page.read_bytes()) if page.exists() else "MISSING"
        if expected != actual:
            mismatches[page.name] = {"expected_sha256": expected, "actual_sha256": actual}
    require(len(mismatches) == excluded["expected_mismatched_unique_pages"],
            "excluded source integrity state changed; review before rebuilding")
    summary = {"schema_version": 1, "artifact_role": "local_only_walmart_review_history_slice",
               "source_scope": f"Walmart native review identity across {len(spec['sources'])} independently validated existing batches",
               "serving_start_inclusive": START.isoformat(),
               "serving_end_exclusive": (as_of + timedelta(days=1)).isoformat(),
               "source_date_basis": "Raw Walmart reviewSubmissionTime parsed as displayed calendar date; timezone unverified",
               "approval_state": "offline_query_only_no_new_collection_or_production_write",
               "source_spec_path": str(spec_path.relative_to(root)), "source_spec_sha256": digest(spec_bytes),
               "sources": source_summaries,
               "counts": {"retained_all_rows": len(all_rows), "retained_unique_native_identities": len(seen),
                          "before_serving_window": len(all_rows) - len(serving_rows),
                          "serving_rows": len(serving_rows),
                          "serving_unique_native_identities": len({row["identity_sha256"] for row in serving_rows}),
                          "cross_batch_duplicate_identities": 0, "cross_batch_conflicting_identities": 0,
                          "raw_pages_verified": len(page_hashes),
                          "raw_record_drillthrough_verified": len(all_rows),
                          "months_in_window": len(calendar_months),
                          "observed_months_in_window": len(months),
                          "unobserved_months_in_window": len(calendar_months) - len(months),
                          "proven_complete_months": 0},
               "all_rating_buckets": dict(sorted(Counter(str(row["rating"]) for row in all_rows).items())),
               "serving_rating_buckets": dict(sorted(Counter(str(row["rating"]) for row in serving_rows).items())),
               "all_mapping_status_counts": dict(sorted(Counter(row["mapping_status"] for row in all_rows).items())),
               "serving_mapping_status_counts": dict(sorted(Counter(row["mapping_status"] for row in serving_rows).items())),
               "serving_month_counts": dict(sorted(months.items())),
               "period_rating_metrics": period_metrics,
               "monthly_rating_metrics": monthly_metrics,
               "unobserved_months": [month for month in calendar_months if month not in months],
               "outputs_sha256": {"all": digest(all_bytes), "serving": digest(serving_bytes)},
               "output_paths": {"all": str((output_dir / "all_observations.jsonl").relative_to(root)),
                                "serving": str((output_dir / "serving_since_2024.jsonl").relative_to(root))},
               "excluded_source": {"path": excluded["path"], "reason": excluded["reason"],
                                   "mismatched_unique_page_count": len(mismatches),
                                   "evidence_files": mismatches, "included_rows": 0},
               "production_write_executed": False, "bazaarvoice_population_combined": False}
    return all_bytes, serving_bytes, json_bytes(summary)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-spec", type=Path, required=True)
    parser.add_argument("--as-of", type=date.fromisoformat, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--summary", type=Path, required=True)
    parser.add_argument("--mode", choices=("create", "verify", "refresh-summary"), default="verify")
    args = parser.parse_args()
    spec = args.source_spec.resolve()
    output_dir = args.output_dir.resolve()
    summary_path = args.summary.resolve()
    all_bytes, serving_bytes, summary_bytes = build(spec, args.as_of, output_dir)
    outputs = {output_dir / "all_observations.jsonl": all_bytes,
               output_dir / "serving_since_2024.jsonl": serving_bytes}
    seal_path = summary_path.with_suffix(".sha256")
    if args.mode == "create":
        require(not any(path.exists() for path in (*outputs, summary_path, seal_path)), "output already exists")
        output_dir.mkdir(parents=True, exist_ok=False)
        for path, blob in outputs.items():
            path.write_bytes(blob)
            path.chmod(0o444)
        summary_path.write_bytes(summary_bytes)
        seal_path.write_text(digest(summary_bytes) + "\n")
    else:
        for path, blob in outputs.items():
            require(path.read_bytes() == blob, f"derived output changed: {path.name}")
        if args.mode == "refresh-summary":
            summary_path.write_bytes(summary_bytes)
            seal_path.write_text(digest(summary_bytes) + "\n")
        else:
            require(summary_path.read_bytes() == summary_bytes, "summary differs from verified sources")
            require(seal_path.read_text().strip() == digest(summary_bytes), "summary seal mismatch")
    print(json.dumps({"mode": args.mode, "rows_all": all_bytes.count(b"\n"),
                      "rows_serving": serving_bytes.count(b"\n"),
                      "summary_sha256": digest(summary_bytes)}, sort_keys=True))


if __name__ == "__main__":
    main()
