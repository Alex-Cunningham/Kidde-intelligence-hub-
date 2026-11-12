from __future__ import annotations

import hashlib
import re
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from statistics import median
from typing import Any, Iterable, Sequence

from pydantic_core import to_jsonable_python

from src.models.intelligence_v2 import (
    AnalysisDateBasis,
    CustomerLanguageResult,
    EvidenceSufficiency,
    GovernedSignal,
    IntelligenceAnalysisRequest,
    IntelligenceSentiment,
    OpportunityRecommendation,
    PortfolioReviewEvidence,
    ProductPerformanceRanking,
    RankingThresholds,
    RecommendationApprovalStatus,
    ReviewSentimentResult,
    SentimentMethodContract,
)
from src.intelligence.sentiment_v2 import METHOD_KEY as SENTIMENT_METHOD, METHOD_VERSION as SENTIMENT_VERSION, classify_sentiment


ENGINE_VERSION = "portfolio-intelligence-v2.1.0"
CALCULATION_VERSION = "portfolio-metrics-v2.0.0"
THEME_TAXONOMY_VERSION = "portfolio-theme-taxonomy-v2.0.0"
THEME_METHOD = "governed-regex-v2"
LANGUAGE_METHOD = "governed-ngram-v2"
SIGNAL_METHOD = "governed-signal-v2"
RANKING_METHOD = "eligibility-ranking-v1"


@dataclass(frozen=True)
class ThemeRule:
    code: str
    name: str
    patterns: tuple[str, ...]
    signal_type: str

    def matches(self, text: str) -> bool:
        return any(re.search(pattern, text) for pattern in self.patterns)


THEME_RULES: tuple[ThemeRule, ...] = (
    ThemeRule("installation", "Installation", (r"\binstall(?:ation|ed|ing)?\b", r"\bset\s*up\b", r"\bmount(?:ed|ing)?\b", r"\bwiring\b"), "experience"),
    ThemeRule("battery_life", "Battery life", (r"\bbatter(?:y|ies)\b", r"\b10[ -]?year\b", r"\bsealed\s+lithium\b"), "experience"),
    ThemeRule("brand_trust_reliability", "Brand trust / reliability", (r"\btrust(?:ed|worthy)?\b", r"\breliab(?:le|ility)\b", r"\bdependable\b", r"\bbrand\s+name\b"), "strength"),
    ThemeRule("peace_of_mind", "Peace of mind", (r"\bpeace\s+of\s+mind\b", r"\bfeel\s+safe\b", r"\bprotect(?:ed|ion)?\b", r"\breassur(?:e|ing|ance)\b"), "strength"),
    ThemeRule("false_nuisance_alarms", "False / nuisance alarms", (r"\bfalse\s+alarms?\b", r"\bnuisance\s+alarms?\b", r"\bfor\s+no\s+reason\b", r"\brandom(?:ly)?\s+(?:alarm|beep|chirp)"), "negative_driver"),
    ThemeRule("premature_failure", "Premature failure", (r"\bstopped\s+working\b", r"\bdid(?:n['’]t|\s+not)\s+last\b", r"\bfailed?\s+(?:after|within)\b", r"\bdead\s+(?:after|in)\b"), "negative_driver"),
    ThemeRule("led_light_concerns", "LED / light concerns", (r"\bled\b", r"\b(?:bright|blinking|flashing)\s+light\b", r"\bstatus\s+light\b"), "experience"),
    ThemeRule("replacement_end_of_life", "Replacement / end-of-life", (r"\breplac(?:e|ed|ement|ing)\b", r"\bend[ -]?of[ -]?life\b", r"\bexpired\b", r"\bchirp(?:ed|ing)?\b"), "journey"),
    ThemeRule("value_price", "Value / price", (r"\bprice\b", r"\bvalue\b", r"\bexpensive\b", r"\bworth\b"), "value"),
    ThemeRule("connector_compatibility", "Connector / compatibility", (r"\badapter\b", r"\bconnector\b", r"\bcompatible\b", r"\bquick[ -]?connect\b"), "negative_driver"),
    ThemeRule("display_status", "Display / status", (r"\bdisplay\b", r"\breadout\b", r"\bdigital\s+screen\b"), "experience"),
)


POSITIVE_WORDS = frozenset({"easy", "great", "good", "excellent", "love", "reliable", "safe", "simple", "quick", "trust", "perfect", "helpful", "clear"})
NEGATIVE_WORDS = frozenset({"bad", "difficult", "hard", "failed", "failure", "false", "nuisance", "broken", "dead", "poor", "confusing", "bright", "chirping", "problem", "issue", "returned"})
STOPWORDS = frozenset(
    "a an and are as at be been but by for from had has have he her here him his i if in into is it its me my of on or our she so than that the their them there they this to too was we were what when which who will with would you your".split()
)
GENERIC_LANGUAGE = frozenset({
    "alarm", "alarms", "because", "bought", "collected", "detector", "detectors",
    "middle", "product", "products", "promotion", "really", "review", "thing",
    "things", "unit", "units", "very",
})
DISCLOSURE_LANGUAGE = frozenset({
    "review", "reviews", "collected", "part", "promotion", "promotional",
    "complimentary", "complimentarily", "exchange", "honest", "incentivized",
})
TOKEN_PATTERN = re.compile(r"[a-z0-9]+(?:[-'][a-z0-9]+)?")


@dataclass(frozen=True)
class PortfolioIntelligenceConfig:
    ranking_thresholds: RankingThresholds = RankingThresholds()
    language_top_per_sku: int = 20
    language_min_review_count: int = 2
    representative_evidence_limit: int = 10
    signal_min_reviews: int = 3
    signal_min_percentage: Decimal = Decimal("20")


def normalize_rating(rating: Decimal | None, rating_scale: Decimal) -> Decimal | None:
    if rating is None:
        return None
    return (rating / rating_scale * Decimal("5")).quantize(Decimal("0.0001"))


def rating_sentiment(rating_5: Decimal | None) -> IntelligenceSentiment:
    if rating_5 is None:
        return IntelligenceSentiment.UNKNOWN
    if rating_5 >= Decimal("4"):
        return IntelligenceSentiment.POSITIVE
    if rating_5 <= Decimal("2"):
        return IntelligenceSentiment.NEGATIVE
    return IntelligenceSentiment.NEUTRAL


def text_sentiment(title: str | None, body: str | None) -> IntelligenceSentiment:
    """Compatibility wrapper for the governed contextual classifier."""
    return classify_sentiment(title, body).label


def classify_themes(title: str | None, body: str | None) -> tuple[str, ...]:
    text = re.sub(r"\s+", " ", f"{title or ''} {body or ''}".casefold()).strip()
    return tuple(rule.code for rule in THEME_RULES if rule.matches(text))


def _review_basis_date(review: PortfolioReviewEvidence, basis: AnalysisDateBasis) -> date | None:
    if basis == AnalysisDateBasis.REVIEW_DATE:
        return review.review_date
    if basis == AnalysisDateBasis.COLLECTED_DATE:
        return review.collected_at.date()
    return review.observation_date


def _hash(*parts: Any) -> str:
    material = "|".join(str(part) for part in parts)
    return hashlib.sha256(material.encode("utf-8")).hexdigest()


def _scope_groups(reviews: Sequence[PortfolioReviewEvidence]) -> dict[tuple[str, str], list[PortfolioReviewEvidence]]:
    groups: dict[tuple[str, str], list[PortfolioReviewEvidence]] = defaultdict(list)
    for review in reviews:
        keys = (
            ("dataset", review.dataset_key),
            ("brand", review.brand_key),
            ("category", review.category_key),
            ("product", review.product_key),
            ("product_sku", review.sku_key),
            ("source", review.source_key),
        )
        for key in keys:
            groups[key].append(review)
    return groups


def _metric(
    request: IntelligenceAnalysisRequest,
    scope_type: str,
    scope_key: str,
    code: str,
    value: Decimal,
    *,
    numerator: Decimal | None,
    denominator: Decimal | None,
    sample_size: int,
    unit: str,
    evidence_ids: Iterable[str],
    method: str,
) -> dict[str, Any]:
    metric_key = f"{ENGINE_VERSION}:{_hash(request.dataset_key, request.timeframe_start, request.timeframe_end, request.date_basis, scope_type, scope_key, code)[:24]}"
    return {
        "metric_key": metric_key,
        "metric_code": code,
        "scope_type": scope_type,
        "scope_key": scope_key,
        "numeric_value": value,
        "unit": unit,
        "numerator": numerator,
        "denominator": denominator,
        "sample_size": sample_size,
        "evidence_sufficiency": (
            EvidenceSufficiency.ELIGIBLE.value
            if sample_size >= 10
            else EvidenceSufficiency.DIRECTIONAL.value
            if sample_size >= 3
            else EvidenceSufficiency.INSUFFICIENT.value
        ),
        "timeframe_start": request.timeframe_start,
        "timeframe_end": request.timeframe_end,
        "date_basis": request.date_basis.value,
        "calculation_method": method,
        "calculation_version": CALCULATION_VERSION,
        "evidence_review_ids": tuple(sorted(set(evidence_ids))),
    }


def _sentiments(reviews: Sequence[PortfolioReviewEvidence]) -> tuple[list[ReviewSentimentResult], dict[str, IntelligenceSentiment]]:
    results: list[ReviewSentimentResult] = []
    lookup: dict[str, IntelligenceSentiment] = {}
    for review in reviews:
        normalized_rating = normalize_rating(review.rating, review.rating_scale)
        rating_label = rating_sentiment(normalized_rating)
        decision = classify_sentiment(review.title, review.body)
        text_label = decision.label
        prior_raw = review.metadata.get("prior_effective_sentiment")
        prior = IntelligenceSentiment(prior_raw) if prior_raw in {value.value for value in IntelligenceSentiment} else None
        effective = prior if decision.ambiguous and prior is not None else text_label
        result = ReviewSentimentResult(
            review_id=review.review_id,
            normalized_rating_5=normalized_rating,
            rating_sentiment=rating_label,
            text_sentiment=text_label,
            effective_sentiment=effective,
            method_key=SENTIMENT_METHOD,
            method_version=SENTIMENT_VERSION,
            confidence_score=decision.confidence,
            positive_evidence=decision.positive_evidence,
            negative_evidence=decision.negative_evidence,
            ambiguity_reasons=decision.ambiguity_reasons,
            prior_effective_sentiment=prior,
            label_changed=prior is not None and effective != prior,
            evidence_review_ids=(review.review_id,),
        )
        results.append(result)
        lookup[review.review_id] = effective
    return results, lookup


def _metrics(
    request: IntelligenceAnalysisRequest,
    groups: dict[tuple[str, str], list[PortfolioReviewEvidence]],
    sentiments: dict[str, IntelligenceSentiment],
    themes: dict[str, tuple[str, ...]],
) -> list[dict[str, Any]]:
    output: list[dict[str, Any]] = []
    for (scope_type, scope_key), rows in sorted(groups.items()):
        ids = [row.review_id for row in rows]
        rated = [(row, normalize_rating(row.rating, row.rating_scale)) for row in rows if row.rating is not None]
        normalized = [value for _, value in rated if value is not None]
        base = (("captured_review_count", Decimal(len(rows)), ids, "reviews"),)
        for code, value, evidence, unit in base:
            output.append(_metric(request, scope_type, scope_key, code, value, numerator=value, denominator=value, sample_size=len(rows), unit=unit, evidence_ids=evidence, method="count_distinct_governed_reviews"))
        if normalized:
            median_value = Decimal(str(median(normalized)))
            output.append(_metric(request, scope_type, scope_key, "median_captured_review_rating", median_value, numerator=None, denominator=Decimal(len(normalized)), sample_size=len(rows), unit="normalized_stars_out_of_5", evidence_ids=(row.review_id for row, _ in rated), method="median_normalized_captured_ratings"))
        buckets = Counter(int(value.quantize(Decimal("1"), rounding=ROUND_HALF_UP)) for value in normalized)
        for bucket in range(1, 6):
            evidence = [row.review_id for row, value in rated if int(value.quantize(Decimal("1"), rounding=ROUND_HALF_UP)) == bucket]
            output.append(_metric(request, scope_type, scope_key, f"rating_distribution.{bucket}_star", Decimal(buckets[bucket]), numerator=Decimal(buckets[bucket]), denominator=Decimal(len(normalized)), sample_size=len(rows), unit="captured_reviews", evidence_ids=evidence, method="normalized_rating_bucket_count"))
            output.append(_metric(request, scope_type, scope_key, f"rating_distribution.{bucket}_star_percentage", (Decimal(buckets[bucket]) * 100 / Decimal(len(normalized))).quantize(Decimal("0.01")), numerator=Decimal(buckets[bucket]), denominator=Decimal(len(normalized)), sample_size=len(rows), unit="percent_of_rated_captured_reviews", evidence_ids=evidence, method="normalized_rating_bucket_percentage"))
        sentiment_counts = Counter(sentiments[review_id] for review_id in ids)
        for label in IntelligenceSentiment:
            count = sentiment_counts[label]
            evidence = [review_id for review_id in ids if sentiments[review_id] == label]
            output.append(_metric(request, scope_type, scope_key, f"sentiment.{label.value}.count", Decimal(count), numerator=Decimal(count), denominator=Decimal(len(rows)), sample_size=len(rows), unit="captured_reviews", evidence_ids=evidence, method=SENTIMENT_METHOD))
            output.append(_metric(request, scope_type, scope_key, f"sentiment.{label.value}.percentage", (Decimal(count) * 100 / Decimal(len(rows))).quantize(Decimal("0.01")), numerator=Decimal(count), denominator=Decimal(len(rows)), sample_size=len(rows), unit="percent_of_captured_reviews", evidence_ids=evidence, method=SENTIMENT_METHOD))
        for rule in THEME_RULES:
            matching = [review_id for review_id in ids if rule.code in themes[review_id]]
            if not matching:
                continue
            count = Decimal(len(matching))
            output.append(_metric(request, scope_type, scope_key, f"theme.{rule.code}.count", count, numerator=count, denominator=Decimal(len(rows)), sample_size=len(rows), unit="distinct_captured_reviews", evidence_ids=matching, method=THEME_METHOD))
            output.append(_metric(request, scope_type, scope_key, f"theme.{rule.code}.percentage", (count * 100 / Decimal(len(rows))).quantize(Decimal("0.01")), numerator=count, denominator=Decimal(len(rows)), sample_size=len(rows), unit="percent_of_captured_reviews", evidence_ids=matching, method=THEME_METHOD))
    return output


def _negative_drivers(
    request: IntelligenceAnalysisRequest,
    groups: dict[tuple[str, str], list[PortfolioReviewEvidence]],
    sentiments: dict[str, IntelligenceSentiment],
    themes: dict[str, tuple[str, ...]],
    representative_limit: int,
) -> list[dict[str, Any]]:
    output: list[dict[str, Any]] = []
    for (scope_type, scope_key), rows in sorted(groups.items()):
        if scope_type not in {"dataset", "brand", "category", "product", "product_sku"}:
            continue
        negative_rows = {row.review_id: row for row in rows if sentiments[row.review_id] in {IntelligenceSentiment.NEGATIVE, IntelligenceSentiment.MIXED}}
        denominator = len(negative_rows)
        if not denominator:
            continue
        for rule in THEME_RULES:
            ids = sorted(review_id for review_id in negative_rows if rule.code in themes[review_id])
            if not ids:
                continue
            sources = Counter(negative_rows[review_id].source_key for review_id in ids)
            output.append(
                {
                    "driver_code": rule.code,
                    "driver_name": rule.name,
                    "scope_type": scope_type,
                    "scope_key": scope_key,
                    "affected_review_count": len(ids),
                    "denominator_negative_or_mixed_reviews": denominator,
                    "percentage": (Decimal(len(ids)) * 100 / Decimal(denominator)).quantize(Decimal("0.01")),
                    "source_distribution": dict(sorted(sources.items())),
                    "timeframe_start": request.timeframe_start,
                    "timeframe_end": request.timeframe_end,
                    "date_basis": request.date_basis.value,
                    "representative_evidence_ids": tuple(ids[:representative_limit]),
                    "all_evidence_review_ids": tuple(ids),
                    "calculation_method": "distinct_negative_or_mixed_reviews_by_governed_theme",
                    "calculation_version": CALCULATION_VERSION,
                }
            )
    return output


def _negative_driver_metrics(
    request: IntelligenceAnalysisRequest, drivers: Sequence[dict[str, Any]]
) -> list[dict[str, Any]]:
    output: list[dict[str, Any]] = []
    for driver in drivers:
        count = Decimal(driver["affected_review_count"])
        denominator = Decimal(driver["denominator_negative_or_mixed_reviews"])
        common = {
            "request": request,
            "scope_type": driver["scope_type"],
            "scope_key": driver["scope_key"],
            "sample_size": driver["denominator_negative_or_mixed_reviews"],
            "evidence_ids": driver["all_evidence_review_ids"],
            "method": "distinct_negative_or_mixed_reviews_by_governed_theme",
        }
        output.append(
            _metric(
                code=f"negative_driver.{driver['driver_code']}.count",
                value=count,
                numerator=count,
                denominator=denominator,
                unit="distinct_negative_or_mixed_reviews",
                **common,
            )
        )
        output.append(
            _metric(
                code=f"negative_driver.{driver['driver_code']}.percentage",
                value=driver["percentage"],
                numerator=count,
                denominator=denominator,
                unit="percent_of_negative_or_mixed_reviews",
                **common,
            )
        )
    return output


def _language_candidates(text: str) -> Counter[str]:
    tokens = [token for token in TOKEN_PATTERN.findall(text.casefold()) if token not in STOPWORDS]
    output: Counter[str] = Counter()
    for size in (1, 2, 3):
        for index in range(len(tokens) - size + 1):
            phrase_tokens = tokens[index : index + size]
            if all(token in DISCLOSURE_LANGUAGE for token in phrase_tokens):
                continue
            if any(token in GENERIC_LANGUAGE for token in phrase_tokens) and size == 1:
                continue
            if size == 1 and (len(phrase_tokens[0]) < 4 or phrase_tokens[0].isdigit()):
                continue
            phrase = " ".join(phrase_tokens)
            output[phrase] += 1
    return output


def _customer_language(
    reviews: Sequence[PortfolioReviewEvidence],
    sentiments: dict[str, IntelligenceSentiment],
    themes: dict[str, tuple[str, ...]],
    request: IntelligenceAnalysisRequest,
    config: PortfolioIntelligenceConfig,
) -> list[CustomerLanguageResult]:
    aggregates: dict[tuple[str, str, str, str, str, str | None], dict[str, Any]] = {}
    scope_reviews: dict[tuple[str, str], set[str]] = defaultdict(set)
    for review in reviews:
        scope_reviews[(review.sku_key, review.source_key)].add(review.review_id)
        primary_theme = themes[review.review_id][0] if themes[review.review_id] else None
        for phrase, occurrences in _language_candidates(f"{review.title or ''} {review.body or ''}").items():
            key = (review.brand_key, review.sku_key, review.source_key, phrase, sentiments[review.review_id].value, primary_theme)
            bucket = aggregates.setdefault(key, {"occurrences": 0, "review_ids": set(), "dates": []})
            bucket["occurrences"] += occurrences
            bucket["review_ids"].add(review.review_id)
            basis_date = _review_basis_date(review, request.date_basis)
            if basis_date:
                bucket["dates"].append(basis_date)
    candidates: dict[str, list[CustomerLanguageResult]] = defaultdict(list)
    for (brand, sku, source, phrase, sentiment, theme), bucket in aggregates.items():
        review_ids = tuple(sorted(bucket["review_ids"]))
        if len(review_ids) < config.language_min_review_count:
            continue
        dates = bucket["dates"]
        denominator = len(scope_reviews[(sku, source)])
        candidates[sku].append(
            CustomerLanguageResult(
                phrase=phrase,
                normalized_phrase=phrase,
                occurrence_count=bucket["occurrences"],
                review_count=len(review_ids),
                denominator=denominator,
                percentage=(Decimal(len(review_ids)) * 100 / Decimal(denominator)).quantize(Decimal("0.01")),
                sample_size=denominator,
                evidence_sufficiency=EvidenceSufficiency.ELIGIBLE if len(review_ids) >= config.language_min_review_count else EvidenceSufficiency.INSUFFICIENT,
                review_ids=review_ids,
                sentiment=IntelligenceSentiment(sentiment),
                theme_code=theme,
                sku_key=sku,
                brand_key=brand,
                source_key=source,
                period_start=min(dates, default=request.timeframe_start),
                period_end=max(dates, default=request.timeframe_end),
                extraction_method=LANGUAGE_METHOD,
                extraction_version=ENGINE_VERSION,
                display_safety_status="pending_review",
                review_status="candidate",
            )
        )
    output: list[CustomerLanguageResult] = []
    for sku in sorted(candidates):
        ranked = sorted(candidates[sku], key=lambda row: (-row.review_count, -row.occurrence_count, row.normalized_phrase, row.source_key))
        output.extend(ranked[: config.language_top_per_sku])
    return output


def _rankings(
    reviews: Sequence[PortfolioReviewEvidence],
    request: IntelligenceAnalysisRequest,
    thresholds: RankingThresholds,
) -> list[ProductPerformanceRanking]:
    product_rows: dict[str, list[PortfolioReviewEvidence]] = defaultdict(list)
    for review in reviews:
        product_rows[review.product_key].append(review)
    provisional: list[dict[str, Any]] = []
    for product, rows in sorted(product_rows.items()):
        rated = [normalize_rating(row.rating, row.rating_scale) for row in rows if row.rating is not None]
        sources = {row.source_key for row in rows}
        reasons: list[str] = []
        if len(rows) < thresholds.minimum_reviews:
            reasons.append(f"requires at least {thresholds.minimum_reviews} captured reviews")
        if len(sources) < thresholds.minimum_sources:
            reasons.append(f"requires at least {thresholds.minimum_sources} sources")
        if len(rated) < thresholds.minimum_rated_reviews:
            reasons.append(f"requires at least {thresholds.minimum_rated_reviews} rated reviews")
        provisional.append({"product": product, "rows": rows, "rated": rated, "sources": sources, "reasons": reasons, "value": Decimal(str(median(rated))) if rated else None})
    eligible = [row for row in provisional if not row["reasons"]]
    descending_values = sorted({row["value"] for row in eligible}, reverse=True)
    ascending_values = list(reversed(descending_values))
    value_ranks = {value: index + 1 for index, value in enumerate(descending_values)}
    value_bottom_ranks = {value: index + 1 for index, value in enumerate(ascending_values)}
    ranks = {row["product"]: value_ranks[row["value"]] for row in eligible}
    bottom = {row["product"]: value_bottom_ranks[row["value"]] for row in eligible}
    return [
        ProductPerformanceRanking(
            product_key=row["product"],
            sku_keys=tuple(sorted({review.sku_key for review in row["rows"]})),
            metric_code="median_captured_review_rating",
            metric_value=row["value"],
            rank=ranks.get(row["product"]),
            bottom_rank=bottom.get(row["product"]),
            sample_size=len(row["rows"]),
            rated_review_count=len(row["rated"]),
            source_count=len(row["sources"]),
            timeframe_start=request.timeframe_start,
            timeframe_end=request.timeframe_end,
            eligibility=EvidenceSufficiency.ELIGIBLE if not row["reasons"] else EvidenceSufficiency.INSUFFICIENT,
            reason_ineligible="; ".join(row["reasons"]) or None,
            method_version=RANKING_METHOD,
        )
        for row in provisional
    ]


def _signals(
    request: IntelligenceAnalysisRequest,
    negative_drivers: Sequence[dict[str, Any]],
    metrics: Sequence[dict[str, Any]],
    groups: dict[tuple[str, str], list[PortfolioReviewEvidence]],
    config: PortfolioIntelligenceConfig,
) -> list[GovernedSignal]:
    metric_lookup = {(row["scope_type"], row["scope_key"], row["metric_code"]): row["metric_key"] for row in metrics}
    output: list[GovernedSignal] = []
    for driver in negative_drivers:
        if driver["affected_review_count"] < config.signal_min_reviews or driver["percentage"] < config.signal_min_percentage:
            continue
        rows = groups[(driver["scope_type"], driver["scope_key"])]
        sources = len({row.source_key for row in rows})
        sufficiency = EvidenceSufficiency.ELIGIBLE if len(rows) >= 10 and sources >= 2 else EvidenceSufficiency.DIRECTIONAL
        metric_key = metric_lookup.get((driver["scope_type"], driver["scope_key"], f"negative_driver.{driver['driver_code']}.percentage"))
        signal_key = f"{ENGINE_VERSION}:{_hash(request.dataset_key, driver['scope_type'], driver['scope_key'], driver['driver_code'], request.timeframe_start, request.timeframe_end)[:24]}"
        output.append(
            GovernedSignal(
                signal_key=signal_key,
                signal_type="negative_driver_concentration",
                definition="A governed theme recurs among distinct negative or mixed captured reviews above the configured recurrence threshold.",
                scope_type=driver["scope_type"],
                scope_key=driver["scope_key"],
                timeframe_start=request.timeframe_start,
                timeframe_end=request.timeframe_end,
                calculation_method="distinct_negative_or_mixed_reviews_by_governed_theme",
                evidence_sufficiency=sufficiency,
                direction="negative",
                magnitude=driver["percentage"],
                magnitude_unit="percent_of_negative_or_mixed_reviews",
                sample_size=len(rows),
                denominator=Decimal(driver["denominator_negative_or_mixed_reviews"]),
                supporting_metric_keys=(metric_key,) if metric_key else (),
                supporting_review_ids=driver["all_evidence_review_ids"],
                method_version=SIGNAL_METHOD,
            )
        )
    return sorted(output, key=lambda row: row.signal_key)


def analyze_portfolio(
    reviews: Sequence[PortfolioReviewEvidence],
    request: IntelligenceAnalysisRequest,
    *,
    config: PortfolioIntelligenceConfig | None = None,
) -> dict[str, Any]:
    settings = config or PortfolioIntelligenceConfig()
    seen: set[str] = set()
    duplicate_ids: list[str] = []
    selected: list[PortfolioReviewEvidence] = []
    missing_basis_date = 0
    wrong_dataset = 0
    for review in reviews:
        if review.review_id in seen:
            duplicate_ids.append(review.review_id)
            continue
        seen.add(review.review_id)
        if review.dataset_key != request.dataset_key:
            wrong_dataset += 1
            continue
        basis_date = _review_basis_date(review, request.date_basis)
        if basis_date is None and (request.timeframe_start or request.timeframe_end):
            missing_basis_date += 1
            continue
        if request.timeframe_start and basis_date and basis_date < request.timeframe_start:
            continue
        if request.timeframe_end and basis_date and basis_date > request.timeframe_end:
            continue
        selected.append(review)
    if duplicate_ids:
        raise ValueError(f"duplicate review IDs: {', '.join(sorted(set(duplicate_ids))[:10])}")
    if not selected:
        raise ValueError("analysis scope contains no governed reviews")
    selected.sort(key=lambda row: row.review_id)
    sentiment_results, sentiment_lookup = _sentiments(selected)
    theme_lookup = {review.review_id: classify_themes(review.title, review.body) for review in selected}
    groups = _scope_groups(selected)
    metrics = _metrics(request, groups, sentiment_lookup, theme_lookup)
    drivers = _negative_drivers(request, groups, sentiment_lookup, theme_lookup, settings.representative_evidence_limit)
    metrics.extend(_negative_driver_metrics(request, drivers))
    language = _customer_language(selected, sentiment_lookup, theme_lookup, request, settings)
    rankings = _rankings(selected, request, settings.ranking_thresholds)
    signals = _signals(request, drivers, metrics, groups, settings)
    return {
        "analysis_metadata": {
            "engine_version": ENGINE_VERSION,
            "calculation_version": CALCULATION_VERSION,
            "theme_taxonomy_version": THEME_TAXONOMY_VERSION,
            "theme_method": THEME_METHOD,
            "language_method": LANGUAGE_METHOD,
            "sentiment_method": SENTIMENT_METHOD,
            "signal_method": SIGNAL_METHOD,
            "ranking_method": RANKING_METHOD,
            "dataset_key": request.dataset_key,
            "timeframe_start": request.timeframe_start,
            "timeframe_end": request.timeframe_end,
            "date_basis": request.date_basis.value,
            "comparison_set_key": request.comparison_set_key,
            "deterministic": True,
            "azure_contacted": False,
            "writes_enabled": False,
        },
        "population": {
            "captured_review_count": len(selected),
            "brand_count": len({row.brand_key for row in selected}),
            "category_count": len({row.category_key for row in selected}),
            "product_count": len({row.product_key for row in selected}),
            "sku_count": len({row.sku_key for row in selected}),
            "source_count": len({row.source_key for row in selected}),
            "wrong_dataset_exclusions": wrong_dataset,
            "missing_date_basis_exclusions": missing_basis_date,
        },
        "review_identities": tuple(
            {
                "review_id": row.review_id,
                "brand_key": row.brand_key,
                "category_key": row.category_key,
                "product_key": row.product_key,
                "sku_key": row.sku_key,
                "source_key": row.source_key,
                "listing_key": row.listing_key,
                "review_date": row.review_date,
                "collected_date": row.collected_at.date(),
                "observation_date": row.observation_date,
            }
            for row in selected
        ),
        "sentiment_methods": (
            SentimentMethodContract(method_key="rating-threshold-baseline", method_type="rating_derived", version="v1", external_call_required=False),
            SentimentMethodContract(method_key=SENTIMENT_METHOD, method_type="text_aware_deterministic", version=SENTIMENT_VERSION, external_call_required=False),
            SentimentMethodContract(method_key="ai-text-sentiment", method_type="text_aware_ai", version="contract-v1", provider="unassigned", model_identifier="unassigned", external_call_required=True),
        ),
        "theme_taxonomy": tuple({"theme_code": rule.code, "theme_name": rule.name, "signal_type": rule.signal_type, "taxonomy_version": THEME_TAXONOMY_VERSION} for rule in THEME_RULES),
        "sentiment_results": tuple(sentiment_results),
        "theme_assignments": tuple({"review_id": review.review_id, "theme_codes": theme_lookup[review.review_id], "method": THEME_METHOD, "taxonomy_version": THEME_TAXONOMY_VERSION} for review in selected),
        "calculated_metrics": tuple(metrics),
        "negative_drivers": tuple(drivers),
        "customer_language": tuple(language),
        "product_rankings": tuple(rankings),
        "signals": tuple(signals),
    }


def compare_skus(result: dict[str, Any], sku_a: str, sku_b: str) -> dict[str, Any]:
    if sku_a == sku_b:
        raise ValueError("SKU A and SKU B must be different")
    profiles: dict[str, dict[str, Any]] = {}
    for sku in (sku_a, sku_b):
        metrics = [row for row in result["calculated_metrics"] if row["scope_type"] == "product_sku" and row["scope_key"] == sku]
        if not metrics:
            raise ValueError(f"SKU is outside the analyzed population: {sku}")
        metric_values = {row["metric_code"]: row["numeric_value"] for row in metrics}
        themes = sorted(((code.removeprefix("theme.").removesuffix(".percentage"), value) for code, value in metric_values.items() if code.startswith("theme.") and code.endswith(".percentage")), key=lambda item: (-item[1], item[0]))
        drivers = sorted((row for row in result["negative_drivers"] if row["scope_type"] == "product_sku" and row["scope_key"] == sku), key=lambda row: (-row["percentage"], row["driver_code"]))
        language = sorted((row for row in result["customer_language"] if row.sku_key == sku), key=lambda row: (-row.review_count, row.normalized_phrase))
        negative_theme_codes = {rule.code for rule in THEME_RULES if rule.signal_type == "negative_driver"}
        positive_share = metric_values.get("sentiment.positive.percentage", Decimal(0))
        profiles[sku] = {
            "sku_key": sku,
            "review_volume": metric_values.get("captured_review_count", Decimal(0)),
            "median_rating": metric_values.get("median_captured_review_rating"),
            "sentiment": {label.value: metric_values.get(f"sentiment.{label.value}.percentage", Decimal(0)) for label in IntelligenceSentiment},
            "themes": tuple(themes),
            "negative_drivers": tuple(drivers),
            "customer_language": tuple(language),
            "strengths": tuple(item for item in themes if item[0] not in negative_theme_codes and item[1] >= Decimal("20") and positive_share >= Decimal("50"))[:5],
            "weaknesses": tuple((row["driver_code"], row["percentage"]) for row in drivers[:5]),
        }
    return {
        "comparison_method": "dynamic-symmetric-sku-comparison-v1",
        "dataset_key": result["analysis_metadata"]["dataset_key"],
        "timeframe_start": result["analysis_metadata"]["timeframe_start"],
        "timeframe_end": result["analysis_metadata"]["timeframe_end"],
        "date_basis": result["analysis_metadata"]["date_basis"],
        "sku_a": profiles[sku_a],
        "sku_b": profiles[sku_b],
    }


def portfolio_result_to_jsonable(result: dict[str, Any]) -> dict[str, Any]:
    """Convert the deterministic typed result to a JSON-safe persistence payload."""
    return to_jsonable_python(result)


def build_opportunity_candidates(
    signals: Sequence[GovernedSignal], reporting_month: date, *, maximum: int = 3
) -> tuple[OpportunityRecommendation, ...]:
    if maximum < 1 or maximum > 3:
        raise ValueError("monthly opportunity workflow supports 1 to 3 candidates")
    ranked = sorted(signals, key=lambda row: (row.evidence_sufficiency != EvidenceSufficiency.ELIGIBLE, -(row.magnitude or Decimal(0)), row.signal_key))
    return tuple(
        OpportunityRecommendation(
            opportunity_key=f"opportunity:{reporting_month.isoformat()}:{_hash(signal.signal_key)[:16]}",
            reporting_month=reporting_month,
            opportunity=f"Review {signal.scope_key} for {signal.signal_type.replace('_', ' ')}",
            rationale=f"Governed signal {signal.signal_key} has {signal.direction} direction and magnitude {signal.magnitude} {signal.magnitude_unit or ''}.".strip(),
            supporting_signal_ids=(signal.signal_key,),
            supporting_evidence_ids=signal.supporting_review_ids,
            proposed_recommendation=None,
            draft_method=None,
            approval_status=RecommendationApprovalStatus.CANDIDATE,
        )
        for signal in ranked[:maximum]
    )
