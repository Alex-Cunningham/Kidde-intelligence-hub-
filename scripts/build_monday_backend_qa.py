"""Build aggregate-only Monday backend, August, and local PBIP QA evidence."""

from __future__ import annotations

import csv
import hashlib
import json
from collections import Counter
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "exports/monday_backend_qa_2026-10-03.json"
PACKAGE = ROOT / "exports/v2_production_package_2026-10-03_v5"
BUNDLE = ROOT / "data/raw/unified_v2_integration/full_v2_2026-10-03"
REPORT = ROOT / "powerbi/KiddeV2UnifiedLocal"


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def rows(name: str) -> list[dict[str, str]]:
    with (BUNDLE / name).open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def build() -> dict:
    release = json.loads((PACKAGE / "release.json").read_text())
    package_hashes = json.loads((PACKAGE / "package_files_sha256.json").read_text())
    if any(digest(PACKAGE / name) != expected for name, expected in package_hashes.items()):
        raise ValueError("v5 package file hash mismatch")
    if any(digest(ROOT / name) != expected for name, expected in release["artifacts_sha256"].items()):
        raise ValueError("v5 dependency hash mismatch")
    if release["status"] != "HUMAN_REQUIRED" or release["production_write_executed"]:
        raise ValueError("v5 release status changed")
    migration = json.loads((PACKAGE / "migration_approval_TEMPLATE.json").read_text())
    candidate = json.loads((PACKAGE / "candidate_approval_TEMPLATE.json").read_text())
    if migration["approved"] or candidate["approved"]:
        raise ValueError("approval template changed")
    network = json.loads((ROOT / "exports/network_canonicalization_2026-10-03.json").read_text())
    browser = json.loads((ROOT / "exports/monday_browser_qa_2026-10-03.json").read_text())
    connections = browser["connections"]
    primary_ui = connections["primary_displayed_entries"]
    august_ui = connections["august_displayed_entries"]
    if sum(value for key, value in primary_ui.items() if key != "all") != primary_ui["all"] or primary_ui["all"] != 15507:
        raise ValueError("Connections primary destination display no longer reconciles")
    if sum(value for key, value in august_ui.items() if key != "all") != august_ui["all"] or august_ui["all"] != 514:
        raise ValueError("Connections August destination display no longer reconciles")
    benchmark = json.loads((ROOT / "data/templates/august_2026_rr_benchmark.json").read_text())
    historical_benchmarks = json.loads((ROOT / "data/reference/v2_evidence/rr_historical_benchmarks_2026.json").read_text())
    august_exception = next(f for f in historical_benchmarks["fixtures"] if f["fixture_id"] == "august_2026_internal_aggregate_exception")
    august_subtotals = {row["metric"]: row["value"] for row in august_exception["observations"]}
    if (august_subtotals["reviews_received_retailer_rows"], august_subtotals["reviews_received_star_buckets"], august_subtotals["reviews_received_product_rows"]) != (991, 990, 989):
        raise ValueError("source August aggregate exception changed")
    live = json.loads((ROOT / "exports/v2_august_2026_live_reconciliation_2026-10-02.json").read_text())
    native = rows("CanonicalReview.csv")
    destinations = rows("ReviewDestination.csv")
    products = rows("SourceProduct.csv")
    native_dates = rows("NativeDate.csv")
    network_dates = rows("NetworkDate.csv")
    product_keys = {r["source_product_key"] for r in products}
    if (len(native), len(destinations), len(products)) != (4450, 909, 325):
        raise ValueError("unified fact or dimension count changed")
    if len(product_keys) != len(products) or any(r["source_product_key"] not in product_keys for r in native + destinations):
        raise ValueError("source-scoped product dimension violates fact FK grain")
    if len({r["canonical_review_key"] for r in native}) != len(native) or any(r["canonical_review_key"] for r in destinations):
        raise ValueError("canonical/destination identity boundary changed")
    if {r["source_name"] for r in native} != {"bazaarvoice_native_ui"} or {r["source_kind"] for r in destinations} != {"network"}:
        raise ValueError("archive or other source entered default facts")
    native_date_keys = {r["date"] for r in native_dates}
    network_date_keys = {r["date"] for r in network_dates}
    if len(native_date_keys) != len(native_dates) or len(network_date_keys) != len(network_dates):
        raise ValueError("date dimension key repetition")
    if any(r["ui_displayed_posted_date"] not in native_date_keys for r in native):
        raise ValueError("native posted date unmatched")
    if any(r["review_submission_date"] not in network_date_keys for r in destinations):
        raise ValueError("network CSV submission date unmatched")
    ratings = Counter(int(r["rating"]) for r in native)
    if set(ratings) != {1, 2, 3, 4, 5} or sum(star * count for star, count in ratings.items()) != 12100:
        raise ValueError("native rating buckets changed")
    receipt = json.loads((REPORT / "BUILD_RECEIPT.json").read_text())
    relationships = (REPORT / "KiddeV2UnifiedLocal.SemanticModel/definition/relationships.tmdl").read_text()
    native_dax = (REPORT / "KiddeV2UnifiedLocal.SemanticModel/definition/tables/CanonicalReview.tmdl").read_text()
    network_dax = (REPORT / "KiddeV2UnifiedLocal.SemanticModel/definition/tables/ReviewDestination.tmdl").read_text()
    if relationships.count("relationship ") != 4 or relationships.count("crossFilteringBehavior: oneDirection") != 4 or "CanonicalReview.ui_displayed_posted_date\n\ttoColumn: NativeDate.date" not in relationships or "ReviewDestination.review_submission_date\n\ttoColumn: NetworkDate.date" not in relationships:
        raise ValueError("report relationship contract changed")
    if "DISTINCTCOUNT(CanonicalReview[canonical_review_key])" not in native_dax or "DISTINCTCOUNT(ReviewDestination[destination_observation_key])" not in network_dax:
        raise ValueError("report distinct-grain measures changed")
    for predicate in ("rating]=1", "rating] IN {1,2}", "rating] IN {4,5}", "rating]=5"):
        if "KEEPFILTERS(CanonicalReview[" + predicate not in native_dax:
            raise ValueError("rating slicer intersection changed")
    for item in ("'1-Star %'", "'1–2 Star %'", "'4–5 Star %'", "'5-Star %'"):
        if item not in native_dax:
            raise ValueError("rating share measure missing")
    publish = network["AUGUST_2026"]["network_report_content_publish_filter_observations"]["destinations"]
    submitted = network["AUGUST_2026"]["network_csv_submission_month_observations"]["destinations"]
    route = {"Home Depot US": "homedepot", "Walmart": "walmart", "Home Depot CA": "homedepot-canada"}
    ui_route = {"Home Depot US": "hd", "Walmart": "walmart", "Home Depot CA": "hdca", "Target": "target"}
    bridge = []
    for retailer, count in benchmark["retailers"].items():
        key = route.get(retailer)
        item = {"retailer": retailer, "benchmark_posted_aggregate": count,
                "network_content_publish_filter_observations": publish.get(key) if key else None,
                "network_csv_submission_month_observations": submitted.get(key) if key else None,
                "connections_ui_date_range_entries": august_ui.get(ui_route[retailer]) if retailer in ui_route else None,
                "validated_covered_count": None}
        if retailer == "Kidde.com":
            item["native_ui_posted_month_observations"] = network["AUGUST_2026"]["native_ui_displayed_posted_month_rows"]
        bridge.append(item)
    if sum(benchmark["retailers"].values()) != benchmark["total"] or benchmark["total"] != 991:
        raise ValueError("benchmark retailer total changed")
    if live["benchmark_retailer_distinct_review_ids"] != 31:
        raise ValueError("persisted August diagnostic baseline changed")
    return {
        "schema_version": 1,
        "artifact_role": "aggregate_only_backend_and_structural_qa",
        "production_write_executed": False,
        "cloud_upload_executed": False,
        "input_sha256": {str(path.relative_to(ROOT)): digest(path) for path in (
            PACKAGE / "package_files_sha256.json", BUNDLE / "manifest.json", REPORT / "BUILD_RECEIPT.json",
            REPORT / "KiddeV2UnifiedLocal.SemanticModel/definition/relationships.tmdl",
            ROOT / "exports/powerbi_backend_schema_2026-10-03.json",
            ROOT / "exports/network_canonicalization_2026-10-03.json",
            ROOT / "exports/monday_browser_qa_2026-10-03.json",
            ROOT / "data/templates/august_2026_rr_benchmark.json",
            ROOT / "data/reference/v2_evidence/rr_historical_benchmarks_2026.json",
            ROOT / "exports/v2_august_2026_live_reconciliation_2026-10-02.json")},
        "deployment": {
            "package_path": str(PACKAGE.relative_to(ROOT)),
            "package_manifest_sha256": digest(PACKAGE / "package_files_sha256.json"),
            "package_files_verified": len(package_hashes),
            "dependency_files_verified": len(release["artifacts_sha256"]),
            "identity_tables_proposed": release["expected_create_reuse"]["migration011"]["create_tables"],
            "serving_views_proposed": release["expected_create_reuse"]["migration012"]["create_views"],
            "zero_reuse_named_target_guard": True,
            "separate_approvals_present": False,
            "expected_existing_canonical_reviews": release["expected_create_reuse"]["production_canonical_reviews_before"],
            "expected_new_approved_canonical_reviews": release["counts"]["new_approved_canonical_review_rows"],
            "network_rows_authorized_for_azure": release["counts"]["network_destination_rows_authorized_for_azure"],
            "status": release["status"],
        },
        "network_identity": {
            "native_primary": len(native), "native_archive_separate": network["CANONICAL_NATIVE_REVIEWS"]["pre_2024_archive_count"],
            "network_destination_observations": len(destinations),
            "distinct_network_ids": network["NETWORK_DESTINATION_OBSERVATIONS"]["distinct_network_review_ids"],
            "exact_native_network_id_string_overlap": network["NATIVE_NETWORK_OVERLAP"]["exact_review_id_count"],
            "verified_network_only_canonical_reviews": network["CANONICAL_NETWORK_ONLY_REVIEWS"]["verified_count"],
            "unresolved_network_rows": network["UNRESOLVED_NETWORK_ROWS"]["rows"],
            "string_id_equality_is_not_origin_approval": True,
        },
        "connections_ui": {
            "all_date_displayed_reviews": connections["all_date_displayed_reviews"],
            "jan_2024_present_displayed_entries": primary_ui["all"],
            "jan_2024_present_destination_cells_reconcile": True,
            "august_displayed_entries": august_ui["all"],
            "august_destination_cells_reconcile": True,
            "date_basis": connections["date_semantics"],
            "additional_canonical_reviews_proven": 0,
            "powerbi_service_report_is_local_v2": not browser["powerbi_service"]["not_local_v2"],
        },
        "august_bridge": {
            "benchmark_total": benchmark["total"], "benchmark_date_basis": benchmark["date_basis"],
            "retailer_rows": bridge,
            "outside_benchmark_canadian_tire_publish_observations": publish["canadiantire-ca"],
            "outside_benchmark_canadian_tire_csv_submission_observations": submitted["canadiantire-ca"],
            "outside_benchmark_canadian_tire_connections_ui_entries": august_ui["canadiantire"],
            "production_diagnostic_as_of_2026_10_02": {"distinct_benchmark_retailer_rows": 31, "benchmark_comparable": False},
            "reported_star_subtotal": august_subtotals["reviews_received_star_buckets"],
            "reported_product_subtotal": august_subtotals["reviews_received_product_rows"],
            "subtotal_status": "preserved reported discrepancy; not repaired or used as denominator",
            "validated_covered_total": None, "validated_coverage_percentage": None,
        },
        "powerbi_structure": {
            "pages": receipt["pages"], "visuals": sum(receipt["visual_counts"].values()),
            "relationships": 4, "one_direction_relationships": 4, "source_product_dimension_keys": len(product_keys),
            "native_fact_rows": len(native), "native_source_identity_keys": len({r["canonical_review_key"] for r in native}),
            "native_rating_counts": dict(sorted(ratings.items())), "native_rating_sum": 12100,
            "native_date_basis": "UI displayed Posted date within submission-filtered source cohort",
            "network_date_basis": "CSV Review Submission Date",
            "network_fact_rows": len(destinations), "network_canonical_review_links": 0,
            "archive_rows_in_default_fact": 0,
            "runtime_render_verified": False, "runtime_interactions_verified": False,
        },
    }


def main() -> None:
    result = build()
    OUT.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({"output": str(OUT), "sha256": digest(OUT), "status": result["deployment"]["status"]}))


if __name__ == "__main__":
    main()
