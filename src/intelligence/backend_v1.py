from __future__ import annotations

import hashlib
import json
import re
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal
from enum import StrEnum
from pathlib import Path
from typing import Any, Iterable, Sequence


ANALYSIS_VERSION = "backend-v1.0.0"
TAXONOMY_VERSION = "backend-v1-taxonomy-1.0.0"
CALCULATION_VERSION = "backend-v1-calculation-1.0.0"
SENTIMENT_METHOD = "rating-threshold-v1"
THEME_METHOD = "governed-regex-v1"
SUFFICIENCY_POLICY_VERSION = "conservative-evidence-policy-v1"


class EvidenceLayer(StrEnum):
    RAW_OBSERVED_FACT = "raw_observed_fact"
    CALCULATED_METRIC = "calculated_metric"
    DERIVED_CLASSIFICATION = "derived_classification"
    INTELLIGENCE_SIGNAL = "intelligence_signal"


class Sentiment(StrEnum):
    POSITIVE = "positive"
    NEUTRAL = "neutral"
    NEGATIVE = "negative"
    UNKNOWN = "unknown"


class EvidenceStatus(StrEnum):
    SUFFICIENT = "SUFFICIENT"
    DIRECTIONAL = "DIRECTIONAL"
    INSUFFICIENT = "INSUFFICIENT_EVIDENCE"


class ReconciliationStatus(StrEnum):
    REPRODUCED = "REPRODUCED"
    PARTIAL = "PARTIALLY_REPRODUCED"
    NOT_REPRODUCED = "NOT_REPRODUCED"


@dataclass(frozen=True)
class ThemeRule:
    code: str
    name: str
    patterns: tuple[str, ...]
    excluded_patterns: tuple[str, ...] = ()
    signal_type: str = "watch"

    def matches(self, text: str) -> bool:
        return any(re.search(pattern, text) for pattern in self.patterns) and not any(
            re.search(pattern, text) for pattern in self.excluded_patterns
        )


# These rules intentionally cover only concepts observed in the reviewed corpus.
# Word boundaries and phrase-level context avoid broad fragments such as "life"
# or "wire" assigning unrelated text.
THEME_RULES: tuple[ThemeRule, ...] = (
    ThemeRule(
        "installation_setup",
        "Installation / setup",
        (
            r"\b(?:easy|simple|quick)(?:ly)?\s+(?:to\s+)?(?:install|set\s*up|mount)",
            r"\binstall(?:ation|ed|ing)?\b",
            r"\bset\s*up\b",
            r"\bmount(?:ed|ing)?\b",
            r"\b(?:drywall\s+)?screws?\b",
            r"\binstructions?\s+(?:were|was|are|make)\s+easy\b",
        ),
        signal_type="strength",
    ),
    ThemeRule(
        "ten_year_battery_convenience",
        "10-year battery convenience",
        (
            r"\b10[\s-]*(?:year|yr)[\s-]*(?:battery|batteries)\b",
            r"\b(?:battery|batteries)\s+(?:for|lasts?)\s+10\s+years?\b",
            r"\bno\s+(?:need|more)\s+(?:to\s+)?(?:change|replace|worry\s+about).{0,35}\bbatter(?:y|ies)\b",
            r"\bnever\s+(?:have\s+to\s+)?(?:change|replace).{0,25}\bbatter(?:y|ies)\b",
            r"\bsealed\s+(?:10[\s-]*year\s+)?battery\b",
        ),
        signal_type="customer_value",
    ),
    ThemeRule(
        "replacement_end_of_life",
        "Replacement / end-of-life",
        (
            r"\breplac(?:e|ed|ement|ing)\b",
            r"\bend[\s-]*of[\s-]*life\b",
            r"\bexpired\s+detectors?\b",
            r"\bcompleted\s+their\s+entire\s+life\b",
            r"\bran\s+its\s+course\b",
            r"\bretired\b",
        ),
        signal_type="watch",
    ),
    ThemeRule(
        "value_price",
        "Value / price",
        (
            r"\bprice\b",
            r"\bpriced\b",
            r"\bvalue\b",
            r"\bbest\s+buy\b",
            r"\bgreat\s+buy\b",
            r"\b(?:less|more)\s+expensive\b",
            r"\bmarked\s+down\b",
            r"\bfor\s+(?:the|my)\s+money\b",
        ),
        signal_type="customer_value",
    ),
    ThemeRule(
        "placement_compact_design",
        "Placement / compact design",
        (
            r"\bcompact\s+design\b",
            r"\bslim\s+profile\b",
            r"\bsleek\s+(?:design|looking)?\b",
            r"\bsmall\s+and\s+fits\b",
            r"\btable\s*top\b",
            r"\bnightstand\b",
            r"\bsits?\s+on\s+(?:a\s+)?(?:shelf|dresser)\b",
            r"\bportable\s+option\b",
            r"\bblends?\s+with\s+home\s+decor\b",
        ),
        signal_type="strength",
    ),
    ThemeRule(
        "safety_peace_of_mind",
        "Safety / peace of mind",
        (
            r"\bpeace\s+of\s+mind\b",
            r"\b(?:stay|feel)\s+safe\b",
            r"\bsafety\b",
            r"\bprotect(?:ed|ion)?\b",
            r"\blife[\s-]*saving\b",
            r"\bup\s+to\s+code\b",
            r"\breassur(?:e|ing|ance)\b",
        ),
        signal_type="strength",
    ),
    ThemeRule(
        "early_failure_short_life",
        "Early failure / short life",
        (
            r"\bstopped\s+working\b",
            r"\blasted\s+less\s+than\b",
            r"\bdid(?:n['’]t|\s+not)\s+(?:even\s+)?last\b",
            r"\bunit\s+is\s+less\s+than\s+\w+\s+years?\s+old\b",
            r"\b(?:won['’]t|will\s+not)\s+(?:even\s+)?go\s+through\s+the\s+test\b",
        ),
        signal_type="friction",
    ),
    ThemeRule(
        "nuisance_random_alarms",
        "Nuisance / random alarms",
        (
            r"\bfalse\s+alarms?\b",
            r"\bnuisance\s+alarms?\b",
            r"\brandom\s+trips?\b",
            r"\balarms?\s+(?:would|will)\s+go\s+off.{0,45}\bfor\s+no\s+reason\b",
            r"\bconstantly\s+trigger\s+false\s+alarms?\b",
        ),
        signal_type="friction",
    ),
    ThemeRule(
        "display_status_confusion",
        "Display / status confusion",
        (
            r"\b(?:display|readout|temperature|temp)\b.{0,60}\b(?:off|assum(?:e|ed)|glorified|confus(?:e|ing))\b",
            r"\b(?:assum(?:e|ed)|glorified|confus(?:e|ing))\b.{0,60}\b(?:display|readout|temperature|temp)\b",
        ),
        signal_type="friction",
    ),
    ThemeRule(
        "connector_adapter_compatibility",
        "Connector / adapter compatibility",
        (
            r"\b(?:different|existing|older|old)\s+(?:home\s+wiring\s+)?connectors?\b",
            r"\bquick[\s-]*connect\s+wiring\s+adapter\b",
            r"\bneed\s+(?:the|a)\s+adapter\b",
            r"\bbuy\s+(?:the|an?)\s+adapter\b",
        ),
        signal_type="friction",
    ),
)


METRIC_NAMES = {
    "captured_review_count": "Captured review count",
    "observed_rating_review_count": "Source-observed rating review count",
    "calculated_rating_review_count": "Calculated rating review count",
    "missing_rating_review_count": "Missing rating review count",
    "positive_review_count": "Positive review count",
    "neutral_review_count": "Neutral review count",
    "negative_review_count": "Negative review count",
    "unknown_sentiment_review_count": "Unknown sentiment review count",
    "average_captured_review_rating": "Average captured-review rating",
}


def _canonical_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _hash(value: Any) -> str:
    return hashlib.sha256(_canonical_json(value).encode("utf-8")).hexdigest()


def _normalized_rating_type(value: str | None) -> str:
    return {
        "observed_fact": "source_observed",
        "source_observed": "source_observed",
        "calculated_metric": "calculated",
        "calculated": "calculated",
        "missing": "missing",
    }.get(str(value or "missing"), "missing")


def classify_sentiment(rating: Any) -> Sentiment:
    """V1 thresholds: 4-5 positive, 3 neutral, 0-2 negative, absent unknown."""
    if rating is None:
        return Sentiment.UNKNOWN
    value = Decimal(str(rating))
    if value >= Decimal("4"):
        return Sentiment.POSITIVE
    if value <= Decimal("2"):
        return Sentiment.NEGATIVE
    return Sentiment.NEUTRAL


def classify_themes(title: str | None, review_text: str | None) -> tuple[str, ...]:
    text = re.sub(r"\s+", " ", f"{title or ''} {review_text or ''}".casefold()).strip()
    return tuple(rule.code for rule in THEME_RULES if rule.matches(text))


def _scope_key(scope_type: str, scope_reference: str) -> str:
    return f"{scope_type}:{scope_reference}"


def _scope_rows(
    reviews: Sequence[dict[str, Any]], products: Sequence[dict[str, Any]]
) -> list[dict[str, Any]]:
    scopes: list[dict[str, Any]] = [
        {
            "scope_type": "dataset",
            "scope_reference": "approved_12_product_panel",
            "review_ids": [row["review_id"] for row in reviews],
        }
    ]
    for brand in sorted({row["brand"] for row in reviews}):
        scopes.append(
            {
                "scope_type": "brand",
                "scope_reference": brand,
                "review_ids": [row["review_id"] for row in reviews if row["brand"] == brand],
            }
        )
    for category in sorted({row["category"] for row in reviews}):
        scopes.append(
            {
                "scope_type": "category",
                "scope_reference": category,
                "review_ids": [row["review_id"] for row in reviews if row["category"] == category],
            }
        )
    for product in sorted(products, key=lambda row: (row["brand"], row["model_sku"])):
        scopes.append(
            {
                "scope_type": "product_sku",
                "scope_reference": f"{product['brand']}|{product['model_sku']}",
                "brand": product["brand"],
                "category": product["category"],
                "model_sku": product["model_sku"],
                "pair_id": product["pair_id"],
                "review_ids": [
                    row["review_id"]
                    for row in reviews
                    if row["brand"] == product["brand"]
                    and row["model_sku"] == product["model_sku"]
                ],
            }
        )
    for pair_id in sorted({product["pair_id"] for product in products}):
        pair_products = [product for product in products if product["pair_id"] == pair_id]
        identities = {(product["brand"], product["model_sku"]) for product in pair_products}
        scopes.append(
            {
                "scope_type": "matched_product_pair",
                "scope_reference": pair_id,
                "products": [
                    {"brand": product["brand"], "model_sku": product["model_sku"]}
                    for product in sorted(pair_products, key=lambda row: row["brand"])
                ],
                "review_ids": [
                    row["review_id"]
                    for row in reviews
                    if (row["brand"], row["model_sku"]) in identities
                ],
            }
        )
    return scopes


def _population_features(rows: Sequence[dict[str, Any]]) -> dict[str, Any]:
    sources = Counter(row["source"] for row in rows)
    skus = Counter(f"{row['brand']}|{row['model_sku']}" for row in rows)
    observed = sum(row["rating_evidence_type"] == "source_observed" for row in rows)
    calculated = sum(row["rating_evidence_type"] == "calculated" for row in rows)
    size = len(rows)
    return {
        "sample_size": size,
        "products_represented": len(skus),
        "brands_represented": len({row["brand"] for row in rows}),
        "sources_represented": len(sources),
        "source_distribution": dict(sorted(sources.items())),
        "product_distribution": dict(sorted(skus.items())),
        "largest_source_share": round(max(sources.values(), default=0) / size, 4) if size else 0,
        "largest_product_share": round(max(skus.values(), default=0) / size, 4) if size else 0,
        "observed_rating_count": observed,
        "calculated_rating_count": calculated,
        "observed_rating_share": round(observed / size, 4) if size else 0,
        "calculated_rating_share": round(calculated / size, 4) if size else 0,
    }


def assess_population(scope_type: str, rows: Sequence[dict[str, Any]]) -> dict[str, Any]:
    f = _population_features(rows)
    n, products, sources = f["sample_size"], f["products_represented"], f["sources_represented"]
    status = EvidenceStatus.INSUFFICIENT
    reasons: list[str] = []
    if scope_type == "product_sku":
        if n >= 10 and sources >= 2 and f["largest_source_share"] <= 0.85 and f["observed_rating_share"] >= 0.75:
            status = EvidenceStatus.SUFFICIENT
        elif n >= 3:
            status = EvidenceStatus.DIRECTIONAL
        else:
            reasons.append("SKU scope requires at least 3 captured reviews for a directional signal.")
    elif scope_type == "matched_product_pair":
        if n >= 20 and products == 2 and sources >= 3 and f["largest_product_share"] <= 0.65 and f["observed_rating_share"] >= 0.75:
            status = EvidenceStatus.SUFFICIENT
        elif n >= 6 and products == 2 and sources >= 2 and f["largest_product_share"] <= 0.80:
            status = EvidenceStatus.DIRECTIONAL
        else:
            reasons.append("Pair scope requires both products, at least 6 reviews, and at least 2 sources without overconcentration.")
    elif scope_type == "category":
        if n >= 60 and products >= 4 and sources >= 4 and f["largest_product_share"] <= 0.35 and f["observed_rating_share"] >= 0.75:
            status = EvidenceStatus.SUFFICIENT
        elif n >= 12 and products >= 4 and sources >= 2 and f["largest_product_share"] <= 0.55 and f["observed_rating_share"] >= 0.50:
            status = EvidenceStatus.DIRECTIONAL
        else:
            reasons.append("Category scope requires at least 12 reviews across all 4 category products and at least 2 sources.")
    elif scope_type == "brand":
        if n >= 120 and products >= 6 and sources >= 4 and f["largest_product_share"] <= 0.25 and f["observed_rating_share"] >= 0.80:
            status = EvidenceStatus.SUFFICIENT
        elif n >= 50 and products >= 6 and sources >= 3 and f["largest_product_share"] <= 0.35 and f["observed_rating_share"] >= 0.65:
            status = EvidenceStatus.DIRECTIONAL
        else:
            reasons.append("Brand scope requires at least 50 reviews across all 6 products for even a directional brand claim.")
    else:  # reviewed panel / dataset
        if n >= 180 and products >= 12 and sources >= 5 and f["largest_product_share"] <= 0.15 and f["observed_rating_share"] >= 0.80:
            status = EvidenceStatus.SUFFICIENT
        elif n >= 36 and products >= 12 and sources >= 4 and f["largest_product_share"] <= 0.25 and f["observed_rating_share"] >= 0.60:
            status = EvidenceStatus.DIRECTIONAL
        else:
            reasons.append("Panel scope requires at least 36 reviews across all 12 products and 4 sources for directional use.")
    if f["calculated_rating_share"] > 0.50:
        reasons.append("More than half of ratings are calculated; rating-based conclusions must be withheld or downgraded.")
        if status == EvidenceStatus.SUFFICIENT:
            status = EvidenceStatus.DIRECTIONAL
    if f["largest_source_share"] > 0.85 and n >= 3:
        reasons.append("Evidence is highly concentrated in one source.")
        if status == EvidenceStatus.SUFFICIENT:
            status = EvidenceStatus.DIRECTIONAL
    if not reasons:
        reasons.append("The conservative threshold for this scope was met.")
    return {"status": status.value, "policy_version": SUFFICIENCY_POLICY_VERSION, **f, "reasons": reasons}


def _metric(
    population_hash: str,
    scope: dict[str, Any],
    code: str,
    value: int | float,
    review_ids: Sequence[str],
    calculated_at: str,
    *,
    numerator: int | float | None = None,
    denominator: int | float | None = None,
    unit: str = "reviews",
    evidence_ids: Sequence[str] | None = None,
) -> dict[str, Any]:
    scope_key = _scope_key(scope["scope_type"], scope["scope_reference"])
    calculation_key = f"{ANALYSIS_VERSION}:{population_hash[:16]}:{scope_key}:{code}"
    return {
        "evidence_layer": EvidenceLayer.CALCULATED_METRIC.value,
        "calculation_key": calculation_key,
        "metric_code": code,
        "metric_name": METRIC_NAMES.get(code, code.replace("_", " ").title()),
        "scope_type": scope["scope_type"],
        "scope_reference": scope["scope_reference"],
        "numeric_value": value,
        "unit": unit,
        "numerator": numerator,
        "denominator": denominator,
        "sample_size": len(review_ids),
        "calculation_method": (
            THEME_METHOD
            if code.startswith("theme.")
            else "arithmetic_mean_captured_ratings"
            if code == "average_captured_review_rating"
            else "count_distinct_review_ids"
        ),
        "calculation_version": CALCULATION_VERSION,
        "calculated_at": calculated_at,
        "measurement_period": None,
        "evidence_review_ids": sorted(evidence_ids if evidence_ids is not None else review_ids),
    }


def _theme_evidence_status(
    scope_type: str, scope_rows: Sequence[dict[str, Any]], theme_rows: Sequence[dict[str, Any]]
) -> dict[str, Any]:
    population = assess_population(scope_type, scope_rows)
    products = len({f"{row['brand']}|{row['model_sku']}" for row in theme_rows})
    sources = len({row["source"] for row in theme_rows})
    brands = len({row["brand"] for row in theme_rows})
    count = len(theme_rows)
    qualifies = False
    if scope_type == "product_sku":
        qualifies = count >= 2
    elif scope_type == "matched_product_pair":
        qualifies = count >= 3 and products == 2
    elif scope_type == "category":
        qualifies = count >= 4 and products >= 2 and sources >= 2
    elif scope_type == "brand":
        qualifies = count >= 8 and products >= 3 and sources >= 2
    else:
        qualifies = count >= 6 and products >= 3 and brands == 2 and sources >= 2
    status = population["status"] if qualifies else EvidenceStatus.INSUFFICIENT.value
    if status == EvidenceStatus.SUFFICIENT.value and count < 8:
        status = EvidenceStatus.DIRECTIONAL.value
    reasons = list(population["reasons"])
    if not qualifies:
        reasons.append("Theme recurrence and representation threshold was not met for this scope.")
    return {
        "status": status,
        "policy_version": SUFFICIENCY_POLICY_VERSION,
        "evidence_count": count,
        "products_with_theme": products,
        "sources_with_theme": sources,
        "brands_with_theme": brands,
        "reasons": reasons,
    }


def _reconcile(
    themes: dict[str, list[dict[str, Any]]], reviews: Sequence[dict[str, Any]], scopes: Sequence[dict[str, Any]]
) -> list[dict[str, Any]]:
    overall_counts = {code: len(rows) for code, rows in themes.items()}
    installation_count = overall_counts.get("installation_setup", 0)
    largest = max(overall_counts.values(), default=0)
    battery_rows = themes.get("ten_year_battery_convenience", [])
    replacement_rows = themes.get("replacement_end_of_life", [])
    reliability_rows = {
        row["review_id"]: row
        for code in ("early_failure_short_life", "nuisance_random_alarms")
        for row in themes.get(code, [])
    }
    pair_scope = next(row for row in scopes if row["scope_type"] == "matched_product_pair" and row["scope_reference"] == "combo_battery")
    pair_ids = set(pair_scope["review_ids"])
    pair_install = [row for row in themes.get("installation_setup", []) if row["review_id"] in pair_ids]
    pair_battery = [row for row in battery_rows if row["review_id"] in pair_ids]
    pair_reliability = [row for row in reliability_rows.values() if row["review_id"] in pair_ids]
    return [
        {
            "finding": "Installation/setup is the strongest recurring customer signal",
            "status": (ReconciliationStatus.REPRODUCED if installation_count == largest and installation_count >= 6 else ReconciliationStatus.PARTIAL if installation_count >= 4 else ReconciliationStatus.NOT_REPRODUCED).value,
            "governed_result": f"{installation_count} reviews were assigned; largest governed theme count is {largest}.",
            "supporting_review_ids": sorted(row["review_id"] for row in themes.get("installation_setup", [])),
        },
        {
            "finding": "10-year battery convenience is a meaningful value signal",
            "status": (ReconciliationStatus.REPRODUCED if len(battery_rows) >= 6 and len({row['brand'] for row in battery_rows}) == 2 and len({row['model_sku'] for row in battery_rows}) >= 3 else ReconciliationStatus.PARTIAL if len(battery_rows) >= 3 else ReconciliationStatus.NOT_REPRODUCED).value,
            "governed_result": f"{len(battery_rows)} reviews across {len({row['model_sku'] for row in battery_rows})} SKUs and {len({row['brand'] for row in battery_rows})} brands.",
            "supporting_review_ids": sorted(row["review_id"] for row in battery_rows),
        },
        {
            "finding": "Replacement/end-of-life behavior",
            "status": (ReconciliationStatus.REPRODUCED if len(replacement_rows) >= 5 and len({row['model_sku'] for row in replacement_rows}) >= 3 else ReconciliationStatus.PARTIAL if len(replacement_rows) >= 2 else ReconciliationStatus.NOT_REPRODUCED).value,
            "governed_result": f"{len(replacement_rows)} reviews across {len({row['model_sku'] for row in replacement_rows})} SKUs.",
            "supporting_review_ids": sorted(row["review_id"] for row in replacement_rows),
        },
        {
            "finding": "Reliability complaints occur across both brands",
            "status": (ReconciliationStatus.PARTIAL if len(reliability_rows) >= 2 and len({row['brand'] for row in reliability_rows.values()}) == 2 else ReconciliationStatus.NOT_REPRODUCED).value,
            "governed_result": f"{len(reliability_rows)} distinct reviews across {len({row['model_sku'] for row in reliability_rows.values()})} SKUs and {len({row['brand'] for row in reliability_rows.values()})} brands; the separate governed friction themes remain below the panel signal threshold.",
            "supporting_review_ids": sorted(reliability_rows),
        },
        {
            "finding": "Kidde 30CUD10 vs First Alert 1046796 matched-product signal",
            "status": (ReconciliationStatus.PARTIAL if pair_install or pair_battery or pair_reliability else ReconciliationStatus.NOT_REPRODUCED).value,
            "governed_result": f"Pair evidence contains {len(pair_install)} installation, {len(pair_battery)} battery-convenience, and {len(pair_reliability)} distinct reliability-friction review assignments; it supports shared signals but not a review-based brand winner.",
            "supporting_review_ids": sorted({row["review_id"] for row in pair_install + pair_battery + pair_reliability}),
        },
    ]


def analyze_review_evidence(
    evidence: dict[str, Any], *, execution_timestamp: datetime | None = None
) -> dict[str, Any]:
    reviews_input = evidence.get("review_evidence", [])
    products = evidence.get("product_comparison_table", [])
    if len(reviews_input) != 58 or len(products) != 12:
        raise ValueError("Backend V1 analysis requires the approved 58-review, 12-product evidence population")
    if len({row["review_id"] for row in reviews_input}) != len(reviews_input):
        raise ValueError("review evidence IDs must be unique")
    executed = (execution_timestamp or datetime.now(timezone.utc)).astimezone(timezone.utc)
    calculated_at = executed.isoformat().replace("+00:00", "Z")
    population_hash = _hash({"reviews": reviews_input, "products": products})

    reviews: list[dict[str, Any]] = []
    for source_row in sorted(reviews_input, key=lambda row: row["review_id"]):
        rating_type = _normalized_rating_type(source_row.get("rating_evidence_type"))
        sentiment = classify_sentiment(source_row.get("rating"))
        theme_codes = classify_themes(source_row.get("title"), source_row.get("review_text"))
        reviews.append(
            {
                "review_id": source_row["review_id"],
                "brand": source_row["brand"],
                "category": source_row["category"],
                "model_sku": source_row["model_sku"],
                "source": source_row["source"],
                "review_date": source_row.get("review_date"),
                "rating_used": source_row.get("rating"),
                "rating_evidence_type": rating_type,
                "rating_evidence_notes": source_row.get("rating_basis"),
                "classification": sentiment.value,
                "classification_method": SENTIMENT_METHOD,
                "analysis_version": ANALYSIS_VERSION,
                "theme_codes": list(theme_codes),
                "evidence_layer": EvidenceLayer.DERIVED_CLASSIFICATION.value,
            }
        )

    review_lookup = {row["review_id"]: row for row in reviews}
    scopes = _scope_rows(reviews, products)
    metrics: list[dict[str, Any]] = []
    theme_results: list[dict[str, Any]] = []
    sufficiency_results: list[dict[str, Any]] = []
    theme_rows_by_code: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in reviews:
        for code in row["theme_codes"]:
            theme_rows_by_code[code].append(row)

    for scope in scopes:
        rows = [review_lookup[review_id] for review_id in scope["review_ids"]]
        sufficiency = assess_population(scope["scope_type"], rows)
        sufficiency_results.append(
            {
                "scope_type": scope["scope_type"],
                "scope_reference": scope["scope_reference"],
                **sufficiency,
            }
        )
        counts = Counter(row["classification"] for row in rows)
        rating_counts = Counter(row["rating_evidence_type"] for row in rows)
        base_specs = (
            ("captured_review_count", len(rows), rows),
            ("observed_rating_review_count", rating_counts["source_observed"], [row for row in rows if row["rating_evidence_type"] == "source_observed"]),
            ("calculated_rating_review_count", rating_counts["calculated"], [row for row in rows if row["rating_evidence_type"] == "calculated"]),
            ("missing_rating_review_count", rating_counts["missing"], [row for row in rows if row["rating_evidence_type"] == "missing"]),
            ("positive_review_count", counts["positive"], [row for row in rows if row["classification"] == "positive"]),
            ("neutral_review_count", counts["neutral"], [row for row in rows if row["classification"] == "neutral"]),
            ("negative_review_count", counts["negative"], [row for row in rows if row["classification"] == "negative"]),
            ("unknown_sentiment_review_count", counts["unknown"], [row for row in rows if row["classification"] == "unknown"]),
        )
        for code, value, evidence_rows in base_specs:
            metrics.append(
                _metric(population_hash, scope, code, value, scope["review_ids"], calculated_at, numerator=value, denominator=len(rows), evidence_ids=[row["review_id"] for row in evidence_rows])
            )
        rated = [row for row in rows if row["rating_used"] is not None]
        if rated:
            average = round(sum(Decimal(str(row["rating_used"])) for row in rated) / len(rated), 4)
            metrics.append(
                _metric(population_hash, scope, "average_captured_review_rating", float(average), scope["review_ids"], calculated_at, numerator=float(sum(Decimal(str(row["rating_used"])) for row in rated)), denominator=len(rated), unit="stars_out_of_5", evidence_ids=[row["review_id"] for row in rated])
            )
        for rule in THEME_RULES:
            matches = [row for row in rows if rule.code in row["theme_codes"]]
            if not matches:
                continue
            status = _theme_evidence_status(scope["scope_type"], rows, matches)
            theme_result = {
                "theme_code": rule.code,
                "theme_name": rule.name,
                "scope_type": scope["scope_type"],
                "scope_reference": scope["scope_reference"],
                "review_count": len(matches),
                "denominator": len(rows),
                "percentage_of_captured_reviews": round(100 * len(matches) / len(rows), 2),
                "review_ids": sorted(row["review_id"] for row in matches),
                "taxonomy_version": TAXONOMY_VERSION,
                "classification_method": THEME_METHOD,
                "evidence_status": status,
                "evidence_layer": EvidenceLayer.DERIVED_CLASSIFICATION.value,
            }
            theme_results.append(theme_result)
            metrics.extend(
                (
                    _metric(population_hash, scope, f"theme.{rule.code}.mention_count", len(matches), scope["review_ids"], calculated_at, numerator=len(matches), denominator=len(rows), evidence_ids=theme_result["review_ids"]),
                    _metric(population_hash, scope, f"theme.{rule.code}.mention_percentage", round(100 * len(matches) / len(rows), 4), scope["review_ids"], calculated_at, numerator=len(matches), denominator=len(rows), unit="percent_of_captured_reviews", evidence_ids=theme_result["review_ids"]),
                )
            )

    scope_periods: dict[tuple[str, str], dict[str, str | None]] = {}
    for scope in scopes:
        scope_dates = [review_lookup[review_id]["review_date"] for review_id in scope["review_ids"] if review_lookup[review_id]["review_date"]]
        scope_periods[(scope["scope_type"], scope["scope_reference"])] = {
            "start": min(scope_dates, default=None),
            "end": max(scope_dates, default=None),
        }
    for metric in metrics:
        metric["measurement_period"] = scope_periods[(metric["scope_type"], metric["scope_reference"])]
        metric["rating_evidence_distribution"] = dict(
            sorted(
                Counter(review_lookup[review_id]["rating_evidence_type"] for review_id in metric["evidence_review_ids"]).items()
            )
        )

    signal_candidates: list[dict[str, Any]] = []
    overall_themes = [row for row in theme_results if row["scope_type"] == "dataset"]
    for theme in overall_themes:
        if theme["evidence_status"]["status"] == EvidenceStatus.INSUFFICIENT.value:
            continue
        rule = next(rule for rule in THEME_RULES if rule.code == theme["theme_code"])
        metric_keys = [
            row["calculation_key"]
            for row in metrics
            if row["scope_type"] == "dataset"
            and row["scope_reference"] == "approved_12_product_panel"
            and row["metric_code"] in {f"theme.{rule.code}.mention_count", f"theme.{rule.code}.mention_percentage"}
        ]
        signal_candidates.append(
            {
                "scope_type": "dataset",
                "scope_reference": "approved_12_product_panel",
                "signal_type": rule.signal_type,
                "title": f"{rule.name} recurs in the reviewed panel",
                "description": f"Observed review text matched the governed {rule.name.lower()} rule in {theme['review_count']} of {theme['denominator']} captured reviews.",
                "evidence_status": theme["evidence_status"]["status"],
                "sample_size": theme["denominator"],
                "evidence_count": theme["review_count"],
                "supporting_review_ids": theme["review_ids"],
                "supporting_calculated_metric_keys": sorted(metric_keys),
            }
        )

    # Lower-level signals are allowed only when the same governed theme and
    # population policy qualifies at that exact scope. Brand signals are
    # intentionally absent because both brand populations are insufficient.
    for theme in theme_results:
        if theme["scope_type"] not in {"product_sku", "category"}:
            continue
        if theme["evidence_status"]["status"] == EvidenceStatus.INSUFFICIENT.value:
            continue
        rule = next(rule for rule in THEME_RULES if rule.code == theme["theme_code"])
        metric_keys = [
            row["calculation_key"]
            for row in metrics
            if row["scope_type"] == theme["scope_type"]
            and row["scope_reference"] == theme["scope_reference"]
            and row["metric_code"] in {f"theme.{rule.code}.mention_count", f"theme.{rule.code}.mention_percentage"}
        ]
        signal_candidates.append(
            {
                "scope_type": theme["scope_type"],
                "scope_reference": theme["scope_reference"],
                "signal_type": rule.signal_type,
                "title": f"{rule.name} signal for {theme['scope_reference']}",
                "description": f"The governed rule matched {theme['review_count']} of {theme['denominator']} captured reviews at this {theme['scope_type']} scope.",
                "evidence_status": theme["evidence_status"]["status"],
                "sample_size": theme["denominator"],
                "evidence_count": theme["review_count"],
                "supporting_review_ids": theme["review_ids"],
                "supporting_calculated_metric_keys": sorted(metric_keys),
            }
        )

    combo_theme_rows = [
        row for row in theme_results
        if row["scope_type"] == "matched_product_pair"
        and row["scope_reference"] == "combo_battery"
        and row["theme_code"] in {"installation_setup", "ten_year_battery_convenience"}
    ]
    if combo_theme_rows and all(row["evidence_status"]["status"] != EvidenceStatus.INSUFFICIENT.value for row in combo_theme_rows):
        review_ids = sorted({review_id for row in combo_theme_rows for review_id in row["review_ids"]})
        signal_candidates.append(
            {
                "scope_type": "matched_product_pair",
                "scope_reference": "combo_battery",
                "products": ["Kidde|30CUD10 / 21031514", "First Alert|1046796"],
                "signal_type": "competitive",
                "title": "Installation and sealed-battery convenience recur in the matched combo pair",
                "description": "Both matched SKUs have captured review evidence for installation/setup and 10-year battery convenience; this signal does not establish a brand winner.",
                "evidence_status": EvidenceStatus.DIRECTIONAL.value,
                "sample_size": len(next(scope["review_ids"] for scope in scopes if scope["scope_type"] == "matched_product_pair" and scope["scope_reference"] == "combo_battery")),
                "evidence_count": len(review_ids),
                "supporting_review_ids": review_ids,
                "supporting_calculated_metric_keys": sorted(
                    {
                        metric["calculation_key"]
                        for metric in metrics
                        if metric["scope_type"] == "matched_product_pair"
                        and metric["scope_reference"] == "combo_battery"
                        and metric["metric_code"]
                        in {
                            "theme.installation_setup.mention_count",
                            "theme.installation_setup.mention_percentage",
                            "theme.ten_year_battery_convenience.mention_count",
                            "theme.ten_year_battery_convenience.mention_percentage",
                        }
                    }
                ),
            }
        )

    signals: list[dict[str, Any]] = []
    for candidate in signal_candidates:
        signal_key = f"{ANALYSIS_VERSION}:{population_hash[:16]}:{candidate['scope_type']}:{candidate['scope_reference']}:{candidate['signal_type']}:{_hash(candidate['title'])[:12]}"
        signals.append(
            {
                "signal_key": signal_key,
                "analysis_version": ANALYSIS_VERSION,
                "evidence_layer": EvidenceLayer.INTELLIGENCE_SIGNAL.value,
                **candidate,
            }
        )

    reconciliations = _reconcile(theme_rows_by_code, reviews, scopes)
    insufficient = [row for row in sufficiency_results if row["status"] == EvidenceStatus.INSUFFICIENT.value]
    insufficient.extend(
        {
            "scope_type": row["scope_type"],
            "scope_reference": row["scope_reference"],
            "theme_code": row["theme_code"],
            **row["evidence_status"],
        }
        for row in theme_results
        if row["evidence_status"]["status"] == EvidenceStatus.INSUFFICIENT.value
    )
    output = {
        "analysis_metadata": {
            "analysis_version": ANALYSIS_VERSION,
            "taxonomy_rule_version": TAXONOMY_VERSION,
            "calculation_method_version": CALCULATION_VERSION,
            "sentiment_method": SENTIMENT_METHOD,
            "theme_method": THEME_METHOD,
            "evidence_sufficiency_policy_version": SUFFICIENCY_POLICY_VERSION,
            "execution_timestamp": calculated_at,
            "input_population_sha256": population_hash,
            "deterministic_for_identical_input": True,
            "evidence_layers": [layer.value for layer in EvidenceLayer],
        },
        "evidence_population": {
            "captured_review_count": len(reviews),
            "product_count": len(products),
            "sku_count": len({(row["brand"], row["model_sku"]) for row in reviews}),
            "brand_distribution": dict(sorted(Counter(row["brand"] for row in reviews).items())),
            "category_distribution": dict(sorted(Counter(row["category"] for row in reviews).items())),
            "source_distribution": dict(sorted(Counter(row["source"] for row in reviews).items())),
            "rating_evidence_distribution": dict(sorted(Counter(row["rating_evidence_type"] for row in reviews).items())),
            "review_date_range": {
                "start": min(row["review_date"] for row in reviews if row["review_date"]),
                "end": max(row["review_date"] for row in reviews if row["review_date"]),
            },
            "evidence_exclusions": {
                "duplicates_excluded": evidence.get("dataset_coverage", {}).get("duplicates_excluded"),
                "cross_variant_reviews_excluded": evidence.get("dataset_coverage", {}).get("cross_variant_reviews_excluded"),
                "notes": "Existing reviewed exclusions were inherited; no excluded records were reintroduced.",
            },
            "scope_inventory": [
                {key: value for key, value in scope.items() if key != "review_ids"} | {"sample_size": len(scope["review_ids"])}
                for scope in scopes
            ],
        },
        "sentiment_contract": {
            "positive": "rating >= 4",
            "neutral": "rating = 3",
            "negative": "rating <= 2",
            "unknown": "rating missing",
            "calculated_rating_policy": "Calculated ratings remain labeled calculated and are never converted to source-observed evidence.",
        },
        "theme_taxonomy": [
            {"theme_code": rule.code, "theme_name": rule.name, "signal_type": rule.signal_type}
            for rule in THEME_RULES
        ],
        "calculated_metrics": sorted(metrics, key=lambda row: row["calculation_key"]),
        "theme_results": sorted(theme_results, key=lambda row: (row["scope_type"], row["scope_reference"], row["theme_code"])),
        "sentiment_results": reviews,
        "evidence_sufficiency_results": sorted(sufficiency_results, key=lambda row: (row["scope_type"], row["scope_reference"])),
        "intelligence_signals": sorted(signals, key=lambda row: row["signal_key"]),
        "insufficient_evidence_results": sorted(insufficient, key=lambda row: (row["scope_type"], row["scope_reference"], row.get("theme_code", ""))),
        "preliminary_finding_reconciliation": reconciliations,
        "persistence_manifest": {
            "writes_enabled": False,
            "review_analysis_natural_key": "review_id + provider_identifier + model_identifier + analysis_version",
            "calculated_metric_natural_key": "calculation_key",
            "signal_natural_key": "signal_key",
            "review_analysis_count": len(reviews),
            "theme_assignment_count": sum(len(row["theme_codes"]) for row in reviews),
            "calculated_metric_count": len(metrics),
            "intelligence_signal_count": len(signals),
            "signal_review_evidence_link_count": sum(len(row["supporting_review_ids"]) for row in signals),
            "signal_metric_evidence_link_count": sum(len(row["supporting_calculated_metric_keys"]) for row in signals),
        },
    }
    return output


def substantive_output(output: dict[str, Any]) -> dict[str, Any]:
    """Return the deterministic payload, excluding only execution/calculation time."""
    value = json.loads(json.dumps(output))
    value["analysis_metadata"].pop("execution_timestamp", None)
    for metric in value["calculated_metrics"]:
        metric.pop("calculated_at", None)
    return value


def analyze_file(input_path: Path, output_path: Path, *, execution_timestamp: datetime | None = None) -> dict[str, Any]:
    evidence = json.loads(input_path.read_text(encoding="utf-8"))
    result = analyze_review_evidence(evidence, execution_timestamp=execution_timestamp)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return result
