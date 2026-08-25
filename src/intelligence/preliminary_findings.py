from __future__ import annotations

import hashlib
import re
from collections import Counter, defaultdict
from datetime import date
from typing import Any


THEMES: dict[str, tuple[str, ...]] = {
    "installation_setup": ("install", "setup", "set up", "mount", "wire", "connector", "adapter"),
    "reliability": ("reliable", "failed", "defective", "stopped working", "working well", "works great"),
    "false_nuisance_alarms": ("false alarm", "nuisance", "for no reason", "random trip"),
    "battery_experience": ("battery", "chirp", "beeping"),
    "alarm_experience": ("alarm", "loud", "sound"),
    "ease_of_use": ("easy", "simple", "convenient"),
    "features": ("display", "screen", "test", "hush", "led", "self-testing"),
    "interconnectivity_wifi": ("interconnect", "wi-fi", "wifi", "wireless", "connected"),
    "voice_alerts": ("voice", "announce"),
    "troubleshooting": ("reset", "silence", "shut off", "support", "warranty"),
    "perceived_product_lifespan": ("year", "lifespan", "life", "lasted", "end of life"),
    "brand_trust": ("trust", "brand"),
    "peace_of_mind": ("peace of mind", "feel safe", "protect", "safety"),
}


def review_id(product: dict[str, Any], review: dict[str, Any]) -> str:
    material = "|".join(
        str(value or "")
        for value in (
            review.get("source", product["source"]),
            product["model_sku"],
            review.get("review_date"),
            review.get("author"),
            review.get("review_text"),
            review.get("rating"),
        )
    )
    return hashlib.sha256(material.encode("utf-8")).hexdigest()


def review_fingerprint(product: dict[str, Any], review: dict[str, Any]) -> str:
    """Identify syndicated/copied review text across retailer sources."""
    normalized_text = re.sub(
        r"[^a-z0-9]+",
        " ",
        f"{review.get('title', '')} {review.get('review_text', '')}".lower(),
    ).strip()
    material = "|".join(
        (
            product["brand"].lower(),
            product["model_sku"].lower(),
            normalized_text,
        )
    )
    return hashlib.sha256(material.encode("utf-8")).hexdigest()


def validate_panel(panel: dict[str, Any]) -> None:
    products = panel.get("products", [])
    if len(products) != 12:
        raise ValueError(f"matched panel must contain exactly 12 products; found {len(products)}")
    counts = Counter((p["brand"], p["category"]) for p in products)
    for brand in ("Kidde", "First Alert"):
        for category in ("Smoke Alarm", "CO Alarm", "Smoke + CO Alarm"):
            if counts[(brand, category)] != 2:
                raise ValueError(f"expected two {brand} {category} products")
    pair_counts = Counter(p["pair_id"] for p in products)
    if set(pair_counts.values()) != {2}:
        raise ValueError("every pair_id must occur exactly twice")
    for product in products:
        if not product.get("product_url") or not product.get("capture_timestamp"):
            raise ValueError("every product requires a source URL and capture timestamp")
        if product.get("aggregate_review_count") is None:
            raise ValueError("retailer aggregate review count must be explicit")
        for review in product.get("reviews", []):
            if review.get("rating") is None or review.get("review_date") is None or not review.get("review_text"):
                raise ValueError("every captured review requires rating, date, and review text")
            if not review.get("source", product.get("source")):
                raise ValueError("every captured review requires a source")
            if not review.get("source_url", product.get("product_url")):
                raise ValueError("every captured review requires a source URL")
            if not review.get("capture_timestamp", product.get("capture_timestamp")):
                raise ValueError("every captured review requires a capture timestamp")


def analyze_panel(panel: dict[str, Any]) -> dict[str, Any]:
    validate_panel(panel)
    products = panel["products"]
    review_rows: list[dict[str, Any]] = []
    product_rows: list[dict[str, Any]] = []
    seen_fingerprints: set[str] = set()
    computed_duplicates_excluded = 0
    for product in products:
        reviews = product.get("reviews", [])
        product_rows.append({key: value for key, value in product.items() if key != "reviews"})
        for review in reviews:
            fingerprint = review_fingerprint(product, review)
            if fingerprint in seen_fingerprints:
                computed_duplicates_excluded += 1
                continue
            seen_fingerprints.add(fingerprint)
            text = f"{review.get('title', '')} {review.get('review_text', '')}".lower()
            sentiment = "positive" if review["rating"] >= 4 else "negative" if review["rating"] <= 2 else "neutral"
            themes = sorted(
                theme for theme, terms in THEMES.items() if any(term in text for term in terms)
            )
            review_rows.append(
                {
                    **review,
                    "review_id": review_id(product, review),
                    "brand": product["brand"],
                    "category": product["category"],
                    "model_sku": product["model_sku"],
                    "source": review.get("source", product["source"]),
                    "retailer": review.get("retailer", product["retailer"]),
                    "source_url": review.get("source_url", product["product_url"]),
                    "capture_timestamp": review.get(
                        "capture_timestamp", product["capture_timestamp"]
                    ),
                    "rating_evidence_type": review.get(
                        "rating_evidence_type",
                        "calculated_metric"
                        if review.get("source", product["source"]) in {"ebay.com", "ebay.ca"}
                        else "observed_fact",
                    ),
                    "rating_basis": review.get(
                        "rating_basis",
                        "Exact eBay product page reported that every rating in the displayed review corpus was 5 of 5."
                        if review.get("source", product["source"]) in {"ebay.com", "ebay.ca"}
                        else "Individual review rating displayed by the source.",
                    ),
                    "sentiment_bucket": sentiment,
                    "themes": themes,
                    "evidence_type": "observed_fact",
                }
            )

    theme_counts: dict[tuple[str, str, str, str], set[str]] = defaultdict(set)
    denominators: Counter[tuple[str, str]] = Counter()
    for row in review_rows:
        denominators[(row["brand"], row["category"])] += 1
        for theme in row["themes"]:
            theme_counts[(row["brand"], row["category"], row["sentiment_bucket"], theme)].add(
                row["review_id"]
            )

    def theme_table(sentiment: str) -> list[dict[str, Any]]:
        output = []
        for (brand, category, row_sentiment, theme), ids in sorted(theme_counts.items()):
            if row_sentiment != sentiment:
                continue
            denominator = denominators[(brand, category)]
            output.append(
                {
                    "brand": brand,
                    "category": category,
                    "theme": theme,
                    "review_count": len(ids),
                    "sample_review_count": denominator,
                    "percentage_of_captured_reviews": round(len(ids) * 100 / denominator, 1),
                    "review_ids": sorted(ids),
                    "evidence_type": "calculated_metric",
                }
            )
        return output

    ratings = []
    for product in products:
        ratings.append(
            {
                "brand": product["brand"],
                "category": product["category"],
                "model_sku": product["model_sku"],
                "average_star_rating": product["average_star_rating"],
                "retailer_reported_aggregate_review_count": product["aggregate_review_count"],
                "captured_review_count": sum(
                    1
                    for row in review_rows
                    if row["brand"] == product["brand"]
                    and row["model_sku"] == product["model_sku"]
                ),
                "source": product["source"],
                "capture_timestamp": product["capture_timestamp"],
                "evidence_type": "observed_fact",
            }
        )

    product_signals = []
    by_product: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for row in review_rows:
        by_product[(row["brand"], row["model_sku"])].append(row)
    for (brand, model), rows in sorted(by_product.items()):
        counts = Counter(theme for row in rows for theme in row["themes"])
        product_signals.append(
            {
                "brand": brand,
                "model_sku": model,
                "captured_review_count": len(rows),
                "average_captured_review_rating": round(sum(r["rating"] for r in rows) / len(rows), 2),
                "most_observed_themes": counts.most_common(5),
                "review_ids": [r["review_id"] for r in rows],
                "evidence_type": "calculated_metric",
            }
        )

    reviews_per_product = {
        f"{product['brand']} | {product['model_sku']}": sum(
            1
            for row in review_rows
            if row["brand"] == product["brand"] and row["model_sku"] == product["model_sku"]
        )
        for product in products
    }
    collection_exclusions = panel.get("collection_exclusions", {})
    documented_duplicates = int(collection_exclusions.get("duplicates_excluded", 0))

    withhold_client_conclusions = (
        panel["report_metadata"].get("analysis_mode") == "review_collection_only"
    )
    return {
        "report_metadata": panel["report_metadata"],
        "azure_verification": panel["azure_verification"],
        "dataset_coverage": {
            "product_count": len(products),
            "captured_review_count": len(review_rows),
            "captured_reviews_with_text": sum(bool(r.get("review_text")) for r in review_rows),
            "reviews_per_product": reviews_per_product,
            "reviews_by_brand": dict(Counter(r["brand"] for r in review_rows)),
            "reviews_by_category": dict(Counter(r["category"] for r in review_rows)),
            "reviews_by_source": dict(Counter(r["source"] for r in review_rows)),
            "duplicates_excluded": documented_duplicates + computed_duplicates_excluded,
            "cross_variant_reviews_excluded": int(
                collection_exclusions.get("cross_variant_reviews_excluded", 0)
            ),
            "products_below_15_reviews": [
                {"product": product, "captured_review_count": count}
                for product, count in reviews_per_product.items()
                if count < 15
            ],
            "brands": dict(Counter(p["brand"] for p in products)),
            "categories": dict(Counter(p["category"] for p in products)),
            "sources": dict(Counter(p["source"] for p in products)),
            "date_range": {
                "min_review_date": min((r["review_date"] for r in review_rows), default=None),
                "max_review_date": max((r["review_date"] for r in review_rows), default=None),
            },
            "limitations": panel["limitations"],
            "evidence_type": "calculated_metric",
        },
        "product_comparison_table": product_rows,
        "rating_review_count_comparison": ratings,
        "positive_themes_by_brand_category": theme_table("positive"),
        "negative_friction_themes_by_brand_category": theme_table("negative"),
        "product_level_signals": product_signals,
        "client_conclusions_status": (
            "withheld for review-expansion phase"
            if withhold_client_conclusions
            else "included"
        ),
        "potential_kidde_strengths": [] if withhold_client_conclusions else panel["interpretations"]["potential_kidde_strengths"],
        "potential_kidde_weaknesses": [] if withhold_client_conclusions else panel["interpretations"]["potential_kidde_weaknesses"],
        "potential_competitive_opportunities": [] if withhold_client_conclusions else panel["interpretations"]["potential_competitive_opportunities"],
        "consumer_recommendations": [] if withhold_client_conclusions else panel["recommendations"]["consumer"],
        "product_recommendations": [] if withhold_client_conclusions else panel["recommendations"]["product"],
        "social_content_recommendations": [] if withhold_client_conclusions else panel["recommendations"]["social_content"],
        "review_evidence": review_rows,
    }
