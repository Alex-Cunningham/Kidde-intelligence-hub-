from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from pydantic import ValidationError

from src.models.portfolio import GovernedReviewBatchContract
from src.models.reviews import CollectedReview


class ReviewBatchLoadError(ValueError):
    pass


@dataclass(frozen=True)
class GovernedReviewBatchLoadResult:
    batch: GovernedReviewBatchContract
    reviews: list[CollectedReview]


def load_governed_review_batch(path: Path) -> GovernedReviewBatchLoadResult:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
        batch = GovernedReviewBatchContract.model_validate(payload)
        return GovernedReviewBatchLoadResult(batch=batch, reviews=batch.to_collected_reviews())
    except (OSError, json.JSONDecodeError, ValidationError, ValueError) as exc:
        raise ReviewBatchLoadError(f"invalid governed review batch {path}: {exc}") from exc
