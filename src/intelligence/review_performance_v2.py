"""Offline acceptance oracle for the V2 captured-review rating contract."""
from __future__ import annotations

from collections import Counter
from datetime import date
from decimal import Decimal
from typing import Iterable

from pydantic import BaseModel, ConfigDict, Field, model_validator


class ReviewPerformanceRow(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    review_id: int
    review_posted_date: date | None
    collected_date: date
    retailer: str
    model_id: int | None = None
    retailer_sku_id: int | None = None
    mapping_status: str
    rating: Decimal | None = None
    rating_scale: Decimal = Decimal("5")
    rating_evidence_type: str = "missing"
    sentiment: str | None = None
    themes: tuple[str, ...] = ()

    @model_validator(mode="after")
    def validate_identity_and_rating(self):
        if self.rating is not None and not (1 <= self.rating <= 5):
            raise ValueError("rating must be between 1 and 5")
        if self.mapping_status != "exact" and (self.model_id is not None or self.retailer_sku_id is not None):
            raise ValueError("unapproved or cross-variant mapping cannot attribute model/SKU")
        if self.rating is None and self.rating_evidence_type != "missing":
            raise ValueError("missing rating needs missing evidence type")
        return self


def summarize_reviews(rows: Iterable[ReviewPerformanceRow], *, start: date | None = None,
                      end_exclusive: date | None = None, retailer: str | None = None,
                      model_id: int | None = None) -> dict:
    selected: dict[int, ReviewPerformanceRow] = {}
    for row in rows:
        if row.review_id in selected:
            raise ValueError(f"duplicate review grain: {row.review_id}")
        selected[row.review_id] = row
    eligible = [r for r in selected.values()
                if (start is None or (r.review_posted_date is not None and r.review_posted_date >= start))
                and (end_exclusive is None or (r.review_posted_date is not None and r.review_posted_date < end_exclusive))
                and (retailer is None or r.retailer == retailer)
                and (model_id is None or r.model_id == model_id)]
    rated = [r for r in eligible if r.rating_evidence_type == "source_observed"
             and r.rating_scale == 5 and r.rating in (1, 2, 3, 4, 5)]
    counts = Counter(int(r.rating) for r in rated)
    denom = len(rated)
    pct = lambda n: None if denom == 0 else Decimal(100) * Decimal(n) / Decimal(denom)
    sentiment_counts = Counter(r.sentiment for r in eligible if r.sentiment in {"positive", "negative", "mixed", "neutral"})
    classified = sum(sentiment_counts.values())
    return {
        "review_ids": tuple(sorted(r.review_id for r in eligible)),
        "review_count": len(eligible),
        "rated_review_ids": tuple(sorted(r.review_id for r in rated)),
        "rated_review_count": denom,
        "average_rating": None if denom == 0 else sum((r.rating for r in rated), Decimal(0)) / denom,
        "star_counts": {i: counts[i] for i in range(1, 6)},
        "star_percentages": {i: pct(counts[i]) for i in range(1, 6)},
        "one_two_star_count": counts[1] + counts[2],
        "one_two_star_percentage": pct(counts[1] + counts[2]),
        "four_five_star_count": counts[4] + counts[5],
        "four_five_star_percentage": pct(counts[4] + counts[5]),
        "sentiment_counts": {key: sentiment_counts[key] for key in ("positive", "negative", "mixed", "neutral")},
        "classified_review_count": classified,
    }
