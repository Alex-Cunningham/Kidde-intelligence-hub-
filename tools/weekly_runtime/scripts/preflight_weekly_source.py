#!/usr/bin/env python3
"""Source-neutral SELECT-only review preflight for a bound weekly batch."""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from config.settings import Settings  # noqa: E402
from src.database.connection import AzureSqlConnectionFactory  # noqa: E402
from src.database.power_bi_serving_validation import validate_live_serving_views  # noqa: E402
from src.database.v2_intelligence_validation import select_only_live_validation  # noqa: E402
from src.models.portfolio import GovernedReviewBatchContract  # noqa: E402
from src.processing.weekly_source import load_contract  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--contract", type=Path, required=True)
    args = parser.parse_args()
    contract = load_contract(args.contract)
    batch_path = Path(contract.governed_batch_path)
    batch = GovernedReviewBatchContract.model_validate(json.loads(batch_path.read_text()))
    targets = json.loads(contract.manifest_path.read_text())["targets"]
    target_id = {"walmart_us": "item_id", "home_depot_us": "internet_id", "lowes_us": "lowes_item_id"}[contract.source_key]
    by_item = {str(row[target_id]): row for row in targets}
    destination_items = {str(row.raw_evidence["destination_item_id"]) for row in batch.reviews}
    issues: list[str] = []
    with AzureSqlConnectionFactory(Settings.from_env()).connect() as connection:
        try:
            cursor = connection.cursor()
            source = cursor.execute("SELECT source_id,is_approved,is_active FROM dbo.data_sources WHERE source_name=?", contract.source_name).fetchone()
            if not source or not bool(source[1]) or not bool(source[2]):
                raise RuntimeError("weekly source is missing, inactive, or unapproved")
            source_id = int(source[0])
            listing_by_item = {}
            listing_conflicts = []
            bridge_conflicts = []
            for item in sorted(destination_items):
                target = by_item.get(item)
                if target is None:
                    issues.append(f"batch destination is outside target manifest: {item}"); continue
                rows = cursor.execute("""SELECT listing_id,product_id,source_product_id,listing_url
                    FROM dbo.product_listings WHERE source_id=? AND (source_product_id=? OR listing_url=?)""",
                    source_id, item, str(target["product_url"])).fetchall()
                if len(rows) > 1:
                    listing_conflicts.append(item); continue
                if rows:
                    row = rows[0]; listing_id = int(row[0]); listing_by_item[item] = listing_id
                    sku = cursor.execute("SELECT product_id FROM dbo.product_skus WHERE product_sku_id=? AND is_active=1",
                                         int(target["canonical_product_sku_id"])).fetchone()
                    if not sku or int(row[1]) != int(sku[0]): listing_conflicts.append(item)
                    bridges = cursor.execute("""SELECT product_sku_id,is_primary,mapping_status FROM dbo.product_listing_skus
                        WHERE listing_id=?""", listing_id).fetchall()
                    expected = [value for value in bridges if int(value[0]) == int(target["canonical_product_sku_id"])
                                and bool(value[1]) and str(value[2]) == "confirmed"]
                    if len(expected) != 1: bridge_conflicts.append(item)

            external = [str(row.external_review_id) for row in batch.reviews]
            persisted = {}
            for chunk in _chunks(external, 200):
                marks = ",".join("?" for _ in chunk)
                rows = cursor.execute(f"""SELECT review_id,external_review_id,listing_id,star_rating,rating_evidence_type,
                    review_title,review_text,review_date FROM dbo.reviews WHERE source_id=? AND external_review_id IN ({marks})""",
                    source_id, *chunk).fetchall()
                persisted.update({str(row[1]): row for row in rows})
            review_conflicts = []
            for item in batch.reviews:
                existing = persisted.get(str(item.external_review_id))
                if not existing: continue
                rating = Decimal(existing[3]) if existing[3] is not None else None
                if (rating != item.rating or str(existing[4]) != item.rating_evidence_type.value
                        or str(existing[5] or "") != str(item.title or "")
                        or str(existing[6] or "") != str(item.body or "") or existing[7] != item.review_date):
                    review_conflicts.append(str(item.external_review_id))
            dataset = cursor.execute("SELECT evidence_dataset_id FROM dbo.evidence_datasets WHERE dataset_key=?", batch.batch_key).fetchone()
            review_batch = cursor.execute("SELECT review_batch_id,content_sha256,collection_run_id FROM dbo.review_batches WHERE batch_key=?", batch.batch_key).fetchone()
            batch_conflict = bool(review_batch and review_batch[1] is not None and bytes(review_batch[1]).hex() != batch.content_sha256)
            review_ids = [int(row[0]) for row in persisted.values()]
            mapping_reuse = _count_in(cursor, "review_sku_mappings", "review_id", review_ids)
            batch_bridge_reuse = int(cursor.execute("SELECT COUNT_BIG(*) FROM dbo.review_batch_reviews WHERE review_batch_id=?",
                int(review_batch[0])).fetchone()[0]) if review_batch else 0
            membership_reuse = int(cursor.execute("SELECT COUNT_BIG(*) FROM dbo.evidence_dataset_memberships WHERE evidence_dataset_id=? AND review_id IS NOT NULL",
                int(dataset[0])).fetchone()[0]) if dataset else 0
            statuses = Counter(row.mapping_status.value for row in batch.reviews)
            plan = {
                "product_listings": _entity(len(destination_items) - len(listing_by_item), len(listing_by_item), len(listing_conflicts)),
                "listing_sku_mappings": _entity(len(destination_items) - (len(listing_by_item) - len(bridge_conflicts)), len(listing_by_item) - len(bridge_conflicts), len(bridge_conflicts)),
                "collection_runs": _entity(0 if review_batch and review_batch[2] else 1, 1 if review_batch and review_batch[2] else 0, 0),
                "evidence_datasets": _entity(0 if dataset else 1, 1 if dataset else 0, 0),
                "review_batches": _entity(0 if review_batch else 1, 1 if review_batch else 0, int(batch_conflict)),
                "reviews": _entity(len(batch.reviews) - len(persisted), len(persisted), len(review_conflicts)),
                "review_sku_mappings": {**_entity(len(batch.reviews) - mapping_reuse, mapping_reuse, 0), "status_counts": dict(statuses)},
                "review_batch_reviews": _entity(len(batch.reviews) - batch_bridge_reuse, batch_bridge_reuse, 0),
                "evidence_dataset_memberships": _entity(len(batch.reviews) - membership_reuse, membership_reuse, 0),
            }
            creates = sum(row["create"] for row in plan.values()); reuses = sum(row["reuse"] for row in plan.values())
            conflicts = sum(row["conflict"] for row in plan.values())
            transformation = json.loads(Path(contract.transformation_report_path).read_text())
            intelligence = json.loads(Path(contract.intelligence_output_path).read_text())
            v1 = validate_live_serving_views(cursor, expected_counts=None); v2 = select_only_live_validation(cursor)
            issues.extend(f"listing conflict: {value}" for value in listing_conflicts)
            issues.extend(f"listing/SKU bridge conflict: {value}" for value in bridge_conflicts)
            issues.extend(f"review material conflict: {value}" for value in review_conflicts)
            if batch_conflict: issues.append("review batch content conflict")
            if not v1["validation_passed"]: issues.append("V1 serving validation failed")
            if not v2["validation_passed"]: issues.append("V2 serving validation failed")
            report = {"validation_passed": not issues and conflicts == 0, "azure_contacted": True,
                "writes_enabled": False, "run_id": contract.run_id, "source_key": contract.source_key,
                "batch_key": batch.batch_key, "batch_content_sha256": batch.content_sha256,
                "review_persistence": plan, "creates": creates, "reuses": reuses, "conflicts": conflicts,
                "eligible_reviews": int(transformation["eligible_reviews"]),
                "mapping_statuses": dict(statuses), "projected_v2_scope": _projected_v2(intelligence),
                "listing_reconciliation": {"destinations": len(destination_items), "reused": len(listing_by_item),
                    "conflicts": listing_conflicts, "bridge_conflicts": bridge_conflicts},
                "compatibility": {"v1": v1, "v2": v2}, "issues": issues}
            output = Path(contract.persistence_preflight_path); output.parent.mkdir(parents=True, exist_ok=True)
            output.write_text(json.dumps(report, indent=2, default=str) + "\n")
            print(json.dumps({**report, "report_path": str(output)}, indent=2, default=str))
            return 0 if report["validation_passed"] else 2
        finally:
            connection.rollback()


def _entity(create, reuse, conflict): return {"create": create, "reuse": reuse, "conflict": conflict}
def _chunks(values, size): return [values[index:index + size] for index in range(0, len(values), size)]
def _count_in(cursor, table, column, values):
    if not values: return 0
    return sum(int(cursor.execute(f"SELECT COUNT_BIG(*) FROM dbo.{table} WHERE {column} IN ({','.join('?' for _ in chunk)})", *chunk).fetchone()[0]) for chunk in _chunks(values, 200))


def _projected_v2(value):
    metrics = value.get("calculated_metrics", []); language = value.get("customer_language", [])
    signals = value.get("signals", []); drivers = value.get("negative_drivers", [])
    counts = {"analysis_run": 1 if value.get("population", {}).get("captured_review_count", 0) else 0,
        "review_intelligence": len(value.get("sentiment_results", [])),
        "theme_assignment": sum(len(row.get("theme_codes", [])) for row in value.get("theme_assignments", [])),
        "metric": len(metrics), "metric_review": sum(len(row.get("evidence_review_ids", [])) for row in metrics),
        "negative_driver": len(drivers), "negative_driver_source": len(drivers),
        "customer_language": len(language), "customer_language_review": sum(len(row.get("review_ids", [])) for row in language),
        "product_ranking": len(value.get("product_rankings", [])), "signal": len(signals),
        "signal_metric": len(signals), "signal_review": sum(len(row.get("supporting_review_ids", [])) for row in signals)}
    return {"entity_counts": counts, "total": sum(counts.values())}


if __name__ == "__main__":
    raise SystemExit(main())
