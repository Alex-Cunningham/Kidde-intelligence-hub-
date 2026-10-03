"""Aggregate-only, read-only Bazaarvoice native/network identity assessment.

Run with: python3 analyze.py --repo '/path/to/Kidde Intelligence Hub' --output receipt.json
The output deliberately excludes review IDs, text, titles, and product IDs.
"""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import csv
import hashlib
import json
from pathlib import Path
import unicodedata


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def normalized(value: str | None) -> str:
    return " ".join(unicodedata.normalize("NFC", value or "").casefold().split())


def read_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.open(encoding="utf-8")]


def read_csv(path: Path) -> list[dict]:
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def identity_analysis(native: list[dict], network: list[dict]) -> dict:
    native_ids = [str(row["review_id"]) for row in native]
    network_ids = [row["external_review_id"].strip() for row in network]
    destination_keys = [(row["destination_instance"], row["external_review_id"].strip()) for row in network]
    if len(set(native_ids)) != len(native_ids) or not all(native_ids):
        raise ValueError("native Review IDs are missing or repeated")
    if not all(network_ids) or len(set(destination_keys)) != len(destination_keys):
        raise ValueError("network destination/Review ID is missing or repeated")

    native_signatures = defaultdict(list)
    network_signatures = defaultdict(list)
    native_body_rating = defaultdict(list)
    network_body_rating = defaultdict(list)
    network_repeated = defaultdict(list)

    for row in native:
        body = normalized(row.get("review_text"))
        if body:
            rating = str(row["rating"])
            native_signatures[(normalized(row.get("title")), body, rating)].append(row)
            native_body_rating[(body, rating)].append(row)
    for row in network:
        body = normalized(row.get("review_text"))
        if body:
            rating = str(row["rating"])
            title = normalized(row.get("review_title"))
            network_signatures[(title, body, rating)].append(row)
            network_body_rating[(body, rating)].append(row)
            # Date equality is evidence of a repeated placement, not proof of one original.
            network_repeated[(row["destination_instance"], title, body, rating,
                              row["review_submission_date"])].append(row)

    exact_content_keys = native_signatures.keys() & network_signatures.keys()
    body_hint_keys = native_body_rating.keys() & network_body_rating.keys()
    body_hints = [
        {
            "body_word_count": len(body.split()),
            "title_agrees": any(
                normalized(n.get("title")) == normalized(w.get("review_title"))
                for n in native_body_rating[(body, rating)]
                for w in network_body_rating[(body, rating)]
            ),
            "same_calendar_year": any(
                str(n.get("ui_displayed_posted_date", ""))[:4]
                == str(w.get("review_submission_date", ""))[:4]
                for n in native_body_rating[(body, rating)]
                for w in network_body_rating[(body, rating)]
            ),
        }
        for body, rating in body_hint_keys
    ]
    repeated_groups = [group for group in network_repeated.values() if len(group) > 1]
    same_id_different_destinations = sum(
        count > 1 for count in Counter(network_ids).values()
    )
    exact_id_overlap = len(set(native_ids) & set(network_ids))
    if exact_id_overlap or exact_content_keys:
        # Still report facts, but a promotion decision must be separately reviewed.
        pass
    return {
        "CANONICAL_NATIVE_REVIEWS": {
            "source_identity_count": len(native_ids),
            "jan_2024_present_primary_count": sum(
                row["source_kind"] == "bazaarvoice_native_ui" for row in native
            ),
            "pre_2024_archive_count": sum(
                row["source_kind"] == "bazaarvoice_native_ui_pre2024_archive"
                for row in native
            ),
            "date_analytics_status": "source-filtered UI cohort; individual submission timestamp quarantined",
        },
        "CANONICAL_NETWORK_ONLY_REVIEWS": {
            "verified_count": 0,
            "candidate_count_with_distinct_network_review_ids": len(set(network_ids)),
            "reason": "Distinct network Review ID strings are candidates only; even equal native ID strings cannot establish original identity or a cross-source link",
        },
        "NETWORK_DESTINATION_OBSERVATIONS": {
            "rows": len(network),
            "distinct_destination_review_id_keys": len(set(destination_keys)),
            "distinct_network_review_ids": len(set(network_ids)),
            "same_review_id_across_destinations_in_sample": same_id_different_destinations,
            "duplicate_destination_review_id_keys": len(network) - len(set(destination_keys)),
            "destinations": dict(sorted(Counter(row["destination_instance"] for row in network).items())),
        },
        "NATIVE_NETWORK_OVERLAP": {
            "exact_review_id_count": exact_id_overlap,
            "exact_normalized_title_body_rating_signature_count": len(exact_content_keys),
            "body_rating_only_hint_count": len(body_hint_keys),
            "body_rating_hints_all_short_two_word": bool(body_hints)
            and all(hint["body_word_count"] == 2 for hint in body_hints),
            "body_rating_hints_with_title_agreement": sum(h["title_agrees"] for h in body_hints),
            "body_rating_hints_with_same_calendar_year": sum(h["same_calendar_year"] for h in body_hints),
            "content_hints_used_as_identity": False,
        },
        "UNRESOLVED_NETWORK_ROWS": {
            "rows": len(network),
            "same_destination_date_title_body_rating_repeated_groups": len(repeated_groups),
            "rows_in_repeated_groups": sum(map(len, repeated_groups)),
            "reason": "No verified syndicated-original key; repeated text never merges Review IDs",
        },
    }


def collect(repo: Path) -> dict:
    network_root = repo / "data/raw/network_v2_integration/full_v3_2026-10-03"
    network_manifest = network_root / "manifest.json"
    network_csv = network_root / "NetworkReviewExplorer.csv"
    network_meta = json.loads(network_manifest.read_text())
    if sha256(network_csv) != network_meta["files_sha256"][network_csv.name]:
        raise ValueError("network bundle CSV hash mismatch")
    native_paths = [
        repo / "data/raw/bazaarvoice_native_ui/full_2026-10-03",
        repo / "data/raw/bazaarvoice_native_ui_archive/pre2024_full_2026-10-03",
    ]
    native = []
    hashes = {"network_manifest_sha256": sha256(network_manifest), "network_csv_sha256": sha256(network_csv)}
    for root in native_paths:
        meta = json.loads((root / "manifest.json").read_text())
        staged = root / "staged_ui.jsonl"
        if sha256(staged) != meta["outputs_sha256"][staged.name]:
            raise ValueError(f"native staged hash mismatch: {root}")
        native.extend(read_jsonl(staged))
        hashes[root.name + "_manifest_sha256"] = sha256(root / "manifest.json")
        hashes[root.name + "_staged_sha256"] = sha256(staged)
    network = read_csv(network_csv)
    if len(network) != network_meta["fact_rows"] or len(native) != 8920:
        raise ValueError("sealed input row count mismatch")
    if network_meta["native_union"] or any(
        row["unique_syndicated_original_proven"] != "False" for row in network
    ):
        raise ValueError("network original-identity status changed; reassess before using this receipt")

    result = identity_analysis(native, network)
    network_products = {row["source_product_id"] for row in network}
    native_products = set()
    for root in [
        repo / "data/raw/bazaarvoice_ui_products/full_2026-10-03",
        repo / "data/raw/bazaarvoice_ui_products_archive/pre2024_full_2026-10-03",
    ]:
        native_products.update(row["source_product_id"] for row in read_jsonl(root / "enrichment.jsonl"))
        hashes[root.name + "_product_manifest_sha256"] = sha256(root / "manifest.json")
    shared_product_labels = network_products & native_products
    result["PRODUCT_IDENTITY"] = {
        "network_source_product_ids": len(network_products),
        "native_source_product_ids": len(native_products),
        "exact_string_overlap_count": len(shared_product_labels),
        "network_rows_with_exact_string_overlap": sum(
            row["source_product_id"] in shared_product_labels for row in network
        ),
        "approved_native_network_product_join_count": 0,
        "reason": "Equal source ID strings do not prove a shared product namespace",
    }

    benchmark_path = repo / "data/templates/august_2026_rr_benchmark.json"
    benchmark = json.loads(benchmark_path.read_text())
    hashes["august_benchmark_sha256"] = sha256(benchmark_path)
    receipt_path = repo / "exports/bazaarvoice_network_completed_ui_2026-10-03.json"
    receipt = json.loads(receipt_path.read_text())
    if "Content publish date" not in receipt["date_semantics"]:
        raise ValueError("publish-window UI receipt missing")
    hashes["report_ui_receipt_sha256"] = sha256(receipt_path)
    publish_rows = []
    for run_name in ["network_minimal_a_20261003", "network_minimal_b_20261003"]:
        run = repo / "data/raw/bazaarvoice_historical" / run_name
        manifest_path = run / "manifest.json"
        meta = json.loads(manifest_path.read_text())
        source = next(row for row in meta["raw_evidence"] if row["kind"] == "network")
        raw = run / source["stored_path"]
        if sha256(raw) != source["sha256"]:
            raise ValueError(f"publish-window source hash mismatch: {run_name}")
        publish_rows.extend(read_csv(raw))
        hashes[run_name + "_manifest_sha256"] = sha256(manifest_path)
    if len(publish_rows) != 516:
        raise ValueError("August publication-filter cohort count mismatch")
    publication_counts = dict(sorted(Counter(
        row["Network Destination (Destination Instance)"] for row in publish_rows
    ).items()))
    submitted_counts = dict(sorted(Counter(
        row["destination_instance"] for row in network
        if row["review_submission_date"].startswith("2026-08")
    ).items()))
    native_posted_aug = sum(
        row["source_kind"] == "bazaarvoice_native_ui"
        and str(row["ui_displayed_posted_date"]).startswith("2026-08")
        for row in native
    )
    result["AUGUST_2026"] = {
        "benchmark": {"total": benchmark["total"], "retailers": benchmark["retailers"],
                      "date_basis": benchmark["date_basis"], "metric_grain": benchmark["metric_grain"]},
        "network_report_content_publish_filter_observations": {
            "total": len(publish_rows), "destinations": publication_counts,
            "per_review_publish_timestamp_available": False,
        },
        "network_csv_submission_month_observations": {
            "total": sum(submitted_counts.values()), "destinations": submitted_counts,
            "source_timezone_verified": False,
        },
        "native_ui_displayed_posted_month_rows": native_posted_aug,
        "numeric_aggregate_agreement_only": {
            "Home Depot US": publication_counts.get("homedepot"),
            "Home Depot CA": publication_counts.get("homedepot-canada"),
            "Kidde.com": native_posted_aug,
            "agreeing_category_sum": publication_counts.get("homedepot", 0)
            + publication_counts.get("homedepot-canada", 0) + native_posted_aug,
        },
        "walmart_publish_observations_above_benchmark": publication_counts.get("walmart", 0)
        - benchmark["retailers"]["Walmart"],
        "validated_benchmark_coverage_count": None,
        "validated_benchmark_coverage_percentage": None,
        "reason": "Benchmark retailer eligibility, review-posted date and publish-filter equivalence, and original-review grain are unverified; Amazon rows absent",
    }
    result["input_sha256"] = hashes
    result["safety"] = {
        "raw_review_ids_or_text_in_output": False,
        "native_network_union_authorized": False,
        "production_write_executed": False,
    }
    return result


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--repo", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = collect(args.repo)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({"output": str(args.output), "sha256": sha256(args.output),
                      "network_rows": result["NETWORK_DESTINATION_OBSERVATIONS"]["rows"]}))


if __name__ == "__main__":
    main()
