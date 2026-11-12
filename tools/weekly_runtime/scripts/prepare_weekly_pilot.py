#!/usr/bin/env python3
"""Build fresh weekly exact-target manifests from SELECT-only live Azure state."""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections import Counter
from datetime import date, datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from config.settings import Settings  # noqa: E402
from src.database.connection import AzureSqlConnectionFactory  # noqa: E402
from src.database.power_bi_serving_validation import validate_live_serving_views  # noqa: E402
from src.database.v2_intelligence_validation import select_only_live_validation  # noqa: E402

RUN_ID = "2026-W36-pilot-01"
WEEK_OF = "2026-08-31"
SOURCES = {
    "walmart_us": {
        "source_name": "Walmart", "display_name": "Walmart US", "id_field": "item_id",
        "max_targets": 25, "max_pages": 50, "max_raw_reviews": 500,
        "prior_checkpoints": [
            "/Users/millicenthillson/.codex/.chatgpt-projects/g-p-6a73d6b24a188191b0f2e100d5891892/walmart_production_wave1_capture/data/checkpoints/walmart_production_wave1_2026-08-29.json",
            "/Users/millicenthillson/.codex/.chatgpt-projects/g-p-6a73d6b24a188191b0f2e100d5891892/walmart_production_wave3_capture/data/checkpoints/walmart_production_wave3_2026-08-29.json",
        ],
    },
    "home_depot_us": {
        "source_name": "Home Depot US", "display_name": "Home Depot US", "id_field": "internet_id",
        "max_targets": 12, "max_pages": 24, "max_raw_reviews": 240,
        "prior_checkpoints": [
            "/Users/millicenthillson/.codex/.chatgpt-projects/g-p-6a73d6b24a188191b0f2e100d5891892/home_depot_production_wave1_capture/data/checkpoints/home_depot_production_wave1_2026-08-31.json",
        ],
    },
    "lowes_us": {
        "source_name": "Lowe's", "display_name": "Lowe's US", "id_field": "lowes_item_id",
        "max_targets": 12, "max_pages": 24, "max_raw_reviews": 240,
        "prior_checkpoints": [
            "/Users/millicenthillson/.codex/.chatgpt-projects/g-p-6a73d6b24a188191b0f2e100d5891892/lowes_production_wave1_capture/data/checkpoints/lowes_production_wave1_2026-08-31.json",
        ],
    },
}


def canonical_hash(payload) -> str:
    return hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def file_hash(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="SELECT-only weekly pilot manifest preparation")
    parser.add_argument("--run-id", default=RUN_ID)
    parser.add_argument("--week-of", default=WEEK_OF)
    parser.add_argument("--output-root", type=Path)
    args = parser.parse_args(argv)
    date.fromisoformat(args.week_of)
    output = (args.output_root or ROOT / "data/weekly_runs" / args.run_id / "preparation").resolve()
    output.mkdir(parents=True, exist_ok=True)
    prior = _prior_target_index()
    settings = Settings.from_env()
    report = {
        "schema_version": "1.0.0", "run_id": args.run_id, "week_of": args.week_of,
        "prepared_at": datetime.now(timezone.utc).isoformat(), "azure_contacted": False,
        "writes_enabled": False, "sources": {}, "blockers": [],
    }
    manifest_paths = {}
    with AzureSqlConnectionFactory(settings).connect() as connection:
        try:
            cursor = connection.cursor()
            source_rows = cursor.execute("""
                SELECT source_id,source_name,source_type,is_approved,is_active
                FROM dbo.data_sources WHERE source_name IN (?,?,?)
            """, *(row["source_name"] for row in SOURCES.values())).fetchall()
            live_sources = {str(row[1]): row for row in source_rows}
            for source_key, config in SOURCES.items():
                live = live_sources.get(config["source_name"])
                if not live or str(live[2]) != "retailer" or not bool(live[3]) or not bool(live[4]):
                    report["blockers"].append(f"{source_key}: approved active retailer source missing")
                    continue
                source_id = int(live[0])
                listings = _listing_rows(cursor, source_id)
                candidates, blocked = _classify_listings(listings)
                selected = _select_refresh_targets(candidates, int(config["max_targets"]))
                review_baselines = _review_baselines(cursor, source_id, [row["listing_id"] for row in selected])
                targets = [
                    _target(source_key, config, row, prior.get(source_key, {}).get(row["source_product_id"]),
                            review_baselines.get(row["listing_id"], []))
                    for row in selected
                ]
                manifest = {
                    "schema_version": "1.0.0", "manifest_type": "weekly_review_refresh_targets",
                    "run_id": args.run_id, "week_of": args.week_of, "source_key": source_key,
                    "source_name": config["source_name"], "source_id": source_id,
                    "mapping_authority": "live confirmed primary product_listing_skus bridge",
                    "collection_policy": {
                        "mode": "weekly_delta", "fresh_page_one_required": True,
                        "page_two_only_if_new_reviews_and_no_known_boundary": True,
                        "consecutive_known_stop": 3, "wholly_known_page_stop": True,
                        "historical_backfill_permitted": False,
                        "source_review_identity_namespace": config["source_name"],
                        "prior_checkpoints": config["prior_checkpoints"],
                    },
                    "limits": {"max_targets": config["max_targets"], "max_pages_per_target": 2,
                               "max_pages": config["max_pages"], "max_raw_reviews": config["max_raw_reviews"]},
                    "targets": targets,
                }
                manifest["content_sha256"] = canonical_hash(manifest)
                path = output / f"{source_key}_targets.json"
                path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
                manifest_paths[source_key] = path
                category_counts = Counter(row["category_name"] for row in selected)
                brand_counts = Counter(row["brand_name"] for row in selected)
                report["sources"][source_key] = {
                    "source_id": source_id, "source_name": config["source_name"],
                    "live_listings": len(listings), "exact_targets_available": len(candidates),
                    "exact_targets_selected": len(selected),
                    "already_governed_listings": sum(row["review_count"] > 0 for row in candidates),
                    "new_listings": sum(row["review_count"] == 0 for row in candidates),
                    "blocked_targets": len(blocked), "blocked": blocked,
                    "identity_conflicts": sum(row["reason"] != "missing_source_product_id" for row in blocked),
                    "source_product_id_gaps": sum(row["reason"] == "missing_source_product_id" for row in blocked),
                    "brand_distribution": dict(sorted(brand_counts.items())),
                    "category_distribution": dict(sorted(category_counts.items())),
                    "expected_browser_pages": {"minimum": len(selected), "maximum": min(config["max_pages"], len(selected) * 2)},
                    "expected_raw_review_observations": {"bounded_maximum": config["max_raw_reviews"], "not_an_exact_forecast": True},
                    "known_review_identities": sum(len(value) for value in review_baselines.values()),
                    "manifest_path": str(path), "manifest_file_sha256": file_hash(path),
                    "manifest_content_sha256": manifest["content_sha256"],
                }
            v1 = validate_live_serving_views(cursor, expected_counts=None)
            v2 = select_only_live_validation(cursor)
            report["serving_validation"] = {"v1": v1, "v2": v2}
            report["azure_contacted"] = True
            report["validation_passed"] = (
                not report["blockers"] and len(report["sources"]) == 3
                and all(row["exact_targets_selected"] > 0 and row["identity_conflicts"] == 0
                        for row in report["sources"].values())
                and v1["validation_passed"] and v2["validation_passed"]
            )
        finally:
            connection.rollback()
    spec = _run_spec(args.run_id, args.week_of, manifest_paths, report)
    spec_path = output / "run_spec.json"
    spec_path.write_text(json.dumps(spec, indent=2) + "\n", encoding="utf-8")
    report["run_spec_path"] = str(spec_path); report["run_spec_sha256"] = file_hash(spec_path)
    report_path = output / "preparation_report.json"
    report_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"validation_passed": report["validation_passed"], "report": str(report_path),
                      "run_spec": str(spec_path), "sources": report["sources"],
                      "azure_contacted": True, "writes_enabled": False}, indent=2))
    return 0 if report["validation_passed"] else 2


def _listing_rows(cursor, source_id: int) -> list[dict]:
    rows = cursor.execute("""
        SELECT pl.listing_id,pl.product_id,pl.source_product_id,pl.listing_url,pl.listing_title,
               pl.availability_status,pl.last_seen_at,
               bridge.bridge_count,bridge.confirmed_primary_count,bridge.product_sku_id,
               ps.model_number,ps.manufacturer_sku,ps.gtin,ps.variant_name,ps.lifecycle_status,
               ps.is_active_record,p.product_name,p.lifecycle_status,b.brand_name,pc.category_name,
               reviews.review_count,reviews.latest_review_date,reviews.latest_collected_at,
               COUNT_BIG(*) OVER (PARTITION BY pl.source_id,pl.source_product_id) source_identity_count
        FROM dbo.product_listings pl
        JOIN dbo.products p ON p.product_id=pl.product_id
        JOIN dbo.brands b ON b.brand_id=p.brand_id
        JOIN dbo.product_categories pc ON pc.category_id=p.category_id
        OUTER APPLY (
          SELECT COUNT_BIG(*) bridge_count,
                 SUM(CASE WHEN is_primary=1 AND mapping_status='confirmed' THEN 1 ELSE 0 END) confirmed_primary_count,
                 MIN(CASE WHEN is_primary=1 AND mapping_status='confirmed' THEN product_sku_id END) product_sku_id
          FROM dbo.product_listing_skus WHERE listing_id=pl.listing_id
        ) bridge
        LEFT JOIN dbo.product_skus ps ON ps.product_sku_id=bridge.product_sku_id AND ps.product_id=pl.product_id
        OUTER APPLY (
          SELECT COUNT_BIG(*) review_count,MAX(review_date) latest_review_date,MAX(collected_at) latest_collected_at
          FROM dbo.reviews WHERE listing_id=pl.listing_id
        ) reviews
        WHERE pl.source_id=?
        ORDER BY pl.listing_id
    """, source_id).fetchall()
    keys = ("listing_id", "product_id", "source_product_id", "listing_url", "listing_title",
            "availability_status", "last_seen_at", "bridge_count", "confirmed_primary_count",
            "product_sku_id", "model_number", "manufacturer_sku", "gtin", "variant_name",
            "sku_lifecycle_status", "is_active_record", "product_name", "product_lifecycle_status",
            "brand_name", "category_name", "review_count", "latest_review_date", "latest_collected_at",
            "source_identity_count")
    return [{key: row[index] for index, key in enumerate(keys)} for row in rows]


def _classify_listings(rows):
    candidates, blocked = [], []
    for row in rows:
        reason = None
        if not row["source_product_id"]: reason = "missing_source_product_id"
        elif int(row["source_identity_count"]) != 1: reason = "duplicate_source_product_id"
        elif int(row["bridge_count"] or 0) != 1: reason = "listing_bridge_count_not_one"
        elif int(row["confirmed_primary_count"] or 0) != 1: reason = "confirmed_primary_bridge_not_one"
        elif row["product_sku_id"] is None or not bool(row["is_active_record"]): reason = "inactive_or_missing_sku"
        elif str(row["product_lifecycle_status"]) == "discontinued": reason = "discontinued_product"
        if reason:
            blocked.append({"listing_id": int(row["listing_id"]), "source_product_id": row["source_product_id"], "reason": reason})
        else:
            normalized = dict(row)
            for key in ("listing_id", "product_id", "product_sku_id", "review_count"):
                normalized[key] = int(normalized[key] or 0)
            normalized["source_product_id"] = str(normalized["source_product_id"])
            candidates.append(normalized)
    return candidates, blocked


def _select_refresh_targets(rows, limit):
    refresh = [row for row in rows if row["review_count"] > 0]
    new = [row for row in rows if row["review_count"] == 0]
    def key(row):
        timestamp = row["latest_collected_at"] or datetime(1900, 1, 1)
        return (timestamp, -row["review_count"], row["source_product_id"])
    return sorted(refresh, key=key)[:limit] + sorted(new, key=key)[:max(0, limit - len(refresh))]


def _review_baselines(cursor, source_id, listing_ids):
    result = {listing_id: [] for listing_id in listing_ids}
    if not listing_ids: return result
    for start in range(0, len(listing_ids), 300):
        chunk = listing_ids[start:start + 300]
        marks = ",".join("?" for _ in chunk)
        rows = cursor.execute(f"""
            SELECT review_id,listing_id,external_review_id,
                   CONVERT(VARCHAR(64),review_fingerprint,2),review_date,collected_at
            FROM dbo.reviews WHERE source_id=? AND listing_id IN ({marks}) ORDER BY listing_id,review_id
        """, source_id, *chunk).fetchall()
        for row in rows:
            result[int(row[1])].append({
                "review_id": int(row[0]), "external_review_id": row[2],
                "review_fingerprint_sha256": str(row[3]).lower(),
                "review_date": row[4].isoformat() if row[4] else None,
                "collected_at": row[5].isoformat() if row[5] else None,
            })
    return result


def _target(source_key, config, row, prior, baseline):
    target = {
        config["id_field"]: row["source_product_id"], "retailer_item_id": row["source_product_id"],
        "product_url": str(row["listing_url"]), "listing_title": row["listing_title"],
        "brand_name": str(row["brand_name"]), "product_name": str(row["product_name"]),
        "category_name": str(row["category_name"]), "canonical_product_id": row["product_id"],
        "canonical_product_sku_id": row["product_sku_id"], "mapping_status": "exact",
        "manufacturer_model": row["model_number"], "manufacturer_sku": row["manufacturer_sku"],
        "gtin": row["gtin"], "variant_name": row["variant_name"],
        "existing_azure_listing_id": row["listing_id"], "existing_review_count": row["review_count"],
        "availability_status": row["availability_status"],
        "resume": {
            "known_review_count": len(baseline),
            "latest_review_date": row["latest_review_date"].isoformat() if row["latest_review_date"] else None,
            "last_collected_at": row["latest_collected_at"].isoformat() if row["latest_collected_at"] else None,
            "known_external_review_ids": sorted(str(value["external_review_id"]) for value in baseline if value["external_review_id"]),
            "known_review_fingerprints": sorted(value["review_fingerprint_sha256"] for value in baseline),
            "baseline_sha256": canonical_hash(baseline),
        },
        "identity_evidence": {
            "authority": "live confirmed primary listing/SKU bridge",
            "prior_target_manifest_reused": prior is not None,
        },
    }
    if source_key == "lowes_us" and prior:
        target["lowes_product_id"] = prior.get("lowes_product_id")
    if prior:
        target["pack_quantity"] = prior.get("pack_quantity")
        target["manufacturer_identifiers"] = prior.get("manufacturer_identifiers", [])
    return target


def _prior_target_index():
    patterns = {
        "walmart_us": "data/manual/walmart_*targets.json",
        "home_depot_us": "data/manual/home_depot_*targets.json",
        "lowes_us": "data/manual/lowes_*targets.json",
    }
    fields = {"walmart_us": "item_id", "home_depot_us": "internet_id", "lowes_us": "lowes_item_id"}
    result = {key: {} for key in patterns}
    for source_key, pattern in patterns.items():
        for path in ROOT.glob(pattern):
            try: payload = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError): continue
            for row in payload.get("targets", []):
                value = row.get(fields[source_key])
                if value is not None: result[source_key][str(value)] = row
    return result


def _run_spec(run_id, week_of, paths, report):
    sources = []
    work_root = "/Users/millicenthillson/.codex/.chatgpt-projects/g-p-6a73d6b24a188191b0f2e100d5891892"
    for source_key, config in SOURCES.items():
        source_report = report["sources"].get(source_key, {})
        sources.append({
            "source_key": source_key, "display_name": config["display_name"], "browser_required": True,
            "target_manifest": str(paths[source_key]), "target_id_field": config["id_field"],
            "capture_root": f"{work_root}/{source_key}_{run_id}_capture",
            "limits": {"max_targets": source_report.get("exact_targets_selected", 0), "max_pages_per_target": 2,
                       "max_pages": min(config["max_pages"], source_report.get("exact_targets_selected", 0) * 2),
                       "max_raw_reviews": config["max_raw_reviews"]},
            "collection_policy": {"mode": "weekly_delta", "consecutive_known_stop": 3,
                                  "prior_checkpoints": config["prior_checkpoints"]},
            "commands": {},
        })
    return {"schema_version": "1.0.0", "run_id": run_id, "week_of": week_of,
            "maximum_freshness_days": 9,
            "retry_policy": {"maximum_attempts": 3, "backoff_seconds": [60, 300, 900]},
            "sources": sources, "global_commands": {}}


if __name__ == "__main__":
    raise SystemExit(main())
