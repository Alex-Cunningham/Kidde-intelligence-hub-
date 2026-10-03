"""Build a source-scoped, non-approved Bazaarvoice product identity review receipt.

The output is product-level metadata. It does not contain review rows or grant a
V2 model, SKU, review, or cross-source identity approval.
"""

from __future__ import annotations

import csv
import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
PROPOSAL = ROOT / "data/manual/v2_product_identity_candidate_proposal_2026-10-02.json"
CATALOG = ROOT / "data/raw/bazaarvoice_ui_products/full_2026-10-03/raw/catalog.csv"
NATIVE = ROOT / "data/raw/bazaarvoice_ui_products/full_2026-10-03/enrichment.jsonl"
ARCHIVE = ROOT / "data/raw/bazaarvoice_ui_products_archive/pre2024_full_2026-10-03/enrichment.jsonl"
SOURCE_PRODUCTS = ROOT / "data/raw/unified_v2_integration/full_v2_2026-10-03/SourceProduct.csv"
UPC_CANDIDATES = ROOT / "data/raw/unified_v2_integration/full_v2_2026-10-03/ProductUPCCandidates.csv"
OUTPUT = ROOT / "exports/v2_product_source_candidates_2026-10-03.json"


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def csv_rows(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8-sig") as handle:
        return list(csv.DictReader(handle))


def review_product_counts(path: Path) -> Counter[str]:
    counts: Counter[str] = Counter()
    with path.open(encoding="utf-8") as handle:
        for line in handle:
            row = json.loads(line)
            counts[row["source_product_id"]] += 1
    return counts


STRICT_CATEGORY_CLASS = {
    "Smoke Alarms": "Smoke Alarm",
    "Carbon Monoxide Alarms": "Carbon Monoxide Alarm",
    "Combination Alarms": "Smoke + Carbon Monoxide Combo Alarm",
    "Fire Extinguishers": "Fire Extinguisher",
}


def catalog_category_class_conflict(catalog: dict[str, str], model: dict) -> bool | None:
    expected = STRICT_CATEGORY_CLASS.get(catalog["Category"].strip())
    return (model["product_class"] != expected) if expected else None


def classification(catalog: dict[str, str], models_by_brand_code: dict[tuple[str, str], list[dict]]) -> tuple[str, dict | None]:
    code = catalog["Model Number"].strip()
    if not code:
        return "missing_typed_model_number", None
    key = (catalog["Brand"].strip().casefold(), code.casefold())
    matches = models_by_brand_code.get(key, [])
    if not matches:
        return "no_exact_brand_and_model_code_candidate", None
    if len(matches) != 1:
        return "ambiguous_exact_brand_and_model_code", None
    model = matches[0]
    if model["tier"] == "BLOCKED" or model["mapping_status"] == "CONFLICT":
        return "blocked_existing_conflict", model
    if model["tier"] == "TIER_1_EXACT" and catalog_category_class_conflict(catalog, model):
        return "exact_code_catalog_category_conflict", model
    if model["tier"] == "TIER_1_EXACT" and not model["product_class_disagreement"]:
        return "exact_tier1_no_recorded_class_conflict_candidate", model
    return "exact_code_requires_review", model


def build() -> dict:
    proposal = json.loads(PROPOSAL.read_text(encoding="utf-8"))
    if proposal["approved"] or any(m["approved"] for m in proposal["candidate_models"]):
        raise ValueError("Existing proposal approval state changed; review before rebuilding")
    catalog_rows = csv_rows(CATALOG)
    catalog = {row["Product ID"]: row for row in catalog_rows}
    if len(catalog) != len(catalog_rows):
        raise ValueError("Source catalog Product ID is not unique")
    native = review_product_counts(NATIVE)
    archive = review_product_counts(ARCHIVE)
    observed = set(native) | set(archive)
    if not observed <= catalog.keys():
        raise ValueError("Observed Product ID is absent from the bound source catalog")
    models_by_brand_code: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for model in proposal["candidate_models"]:
        models_by_brand_code[(model["brand"].strip().casefold(), model["model_product_code"].strip().casefold())].append(model)
    rows = []
    for product_id in sorted(observed):
        item = catalog[product_id]
        status, model = classification(item, models_by_brand_code)
        rows.append({
            "source_namespace": "bazaarvoice_native_ui_catalog_2026-10-03",
            "source_product_id": product_id,
            "native_2024_present": product_id in native,
            "archive_pre2024_present": product_id in archive,
            "native_observations": native[product_id],
            "archive_observations": archive[product_id],
            "catalog_model_number": item["Model Number"].strip() or None,
            "catalog_brand": item["Brand"].strip() or None,
            "catalog_category": item["Category"].strip() or None,
            "catalog_row_sha256": hashlib.sha256(json.dumps(item, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest(),
            "candidate_model_key": model["candidate_model_key"] if model else None,
            "candidate_tier": model["tier"] if model else None,
            "candidate_product_class": model["product_class"] if model else None,
            "candidate_product_class_disagreement": model["product_class_disagreement"] if model else None,
            "catalog_category_class_conflict": catalog_category_class_conflict(item, model) if model else None,
            "candidate_status": status,
            "v2_mapping_approved": False,
            "review_identity_link_inferred": False,
        })
    summary = dict(sorted(Counter(row["candidate_status"] for row in rows).items()))
    source_products = csv_rows(SOURCE_PRODUCTS)
    upc = csv_rows(UPC_CANDIDATES)
    native_by_token: dict[str, set[str]] = defaultdict(set)
    network_by_token: dict[str, set[str]] = defaultdict(set)
    native_neighbors: dict[str, set[str]] = defaultdict(set)
    network_neighbors: dict[str, set[str]] = defaultdict(set)
    for edge in upc:
        if edge["status"] != "exact_source_token_candidate_not_approved" or edge["review_identity_inferred"] != "False":
            raise ValueError("UPC candidate approval or review identity semantics changed")
        n, w, token = edge["native_source_product_key"], edge["network_source_product_key"], edge["upc_token"]
        native_by_token[token].add(n)
        network_by_token[token].add(w)
        native_neighbors[n].add(w)
        network_neighbors[w].add(n)
    if any(row["model_id"] or row["generation"] for row in source_products):
        raise ValueError("Unified SourceProduct now has model or generation assignments")
    return {
        "schema_version": 1,
        "artifact_role": "product_identity_review_candidates_only",
        "approved": False,
        "executable_crosswalk": False,
        "production_write_enabled": False,
        "input_sha256": {str(path.relative_to(ROOT)): sha256(path) for path in (PROPOSAL, CATALOG, NATIVE, ARCHIVE, SOURCE_PRODUCTS, UPC_CANDIDATES)},
        "source_population": {
            "native_review_observations": sum(native.values()),
            "native_source_product_ids": len(native),
            "archive_review_observations": sum(archive.values()),
            "archive_source_product_ids": len(archive),
            "shared_source_product_ids": len(set(native) & set(archive)),
            "union_source_product_ids": len(observed),
        },
        "candidate_status_counts": summary,
        "candidate_model_count_exact_tier1": len({row["candidate_model_key"] for row in rows if row["candidate_status"] == "exact_tier1_no_recorded_class_conflict_candidate"}),
        "unified_source_product_rows": len(source_products),
        "unified_native_source_product_rows": sum(row["source_kind"] == "native" for row in source_products),
        "unified_network_source_product_rows": sum(row["source_kind"] == "network" for row in source_products),
        "upc_candidate_topology": {
            "candidate_edges": len(upc),
            "upc_tokens": len(native_by_token),
            "single_native_single_network_tokens": sum(len(native_by_token[t]) == len(network_by_token[t]) == 1 for t in native_by_token),
            "tokens_with_multiplicity": sum(len(native_by_token[t]) > 1 or len(network_by_token[t]) > 1 for t in native_by_token),
            "strict_isolated_edge_rows": sum(len(native_neighbors[e["native_source_product_key"]]) == len(network_neighbors[e["network_source_product_key"]]) == 1 for e in upc),
            "native_source_product_keys": len(native_neighbors),
            "network_source_product_keys": len(network_neighbors),
            "review_identity_links_approved": 0,
        },
        "ring_conflict": {
            "source_product_id": "RGCUDR-RW",
            "source_catalog_model_number": catalog["RGCUDR-RW"]["Model Number"],
            "candidate_status": next(row["candidate_status"] for row in rows if row["source_product_id"] == "RGCUDR-RW"),
            "second_spelling_RGUCDR_RW_in_catalog": "RGUCDR-RW" in catalog,
            "official_kidde_product_page": "https://www.kidde.com/products/smart/ring-smart-smoke-co-alarm-aa-battery-powered",
            "disposition": "retain_blocked_pending_source_owner_class_and_August_code_resolution",
        },
        "source_product_candidates": rows,
        "limits": [
            "Exact typed model-code evidence creates a proposal only, never V2 model or SKU approval.",
            "The native and archive review observations are separate date populations; this receipt does not create a combined serving fact.",
            "UPC token equality may nominate source product pairs but cannot prove review identity or syndication origin.",
            "Destination-scoped network product keys must not be collapsed into Bazaarvoice Product IDs.",
        ],
    }


def main() -> None:
    receipt = build()
    OUTPUT.write_text(json.dumps(receipt, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({"output": str(OUTPUT), "source_products": receipt["source_population"], "status_counts": receipt["candidate_status_counts"]}, sort_keys=True))


if __name__ == "__main__":
    main()
