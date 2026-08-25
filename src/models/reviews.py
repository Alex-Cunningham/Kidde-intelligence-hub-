from __future__ import annotations

import hashlib
import re
from datetime import date, datetime
from decimal import Decimal
from typing import Any
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from src.models.evidence import RatingEvidenceType
from src.processing.normalization import normalize_identifier


_SPACE = re.compile(r"\s+")
_FINGERPRINT_NOISE = re.compile(r"[^a-z0-9]+")


class CollectedReview(BaseModel):
    """Reviewed source evidence before database identity resolution."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    source_name: str = Field(min_length=1, max_length=300)
    canonical_source_name: str = Field(min_length=1, max_length=300)
    retailer_name: str | None = Field(default=None, max_length=300)
    brand_name: str = Field(min_length=1, max_length=200)
    category_name: str | None = Field(default=None, max_length=200)
    product_name: str = Field(min_length=1, max_length=500)
    model_sku: str = Field(min_length=1, max_length=500)
    listing_url: str = Field(max_length=2048)
    external_review_id: str | None = Field(default=None, max_length=500)
    review_url: str = Field(max_length=2048)
    reviewer_display_name: str | None = Field(default=None, max_length=500)
    review_title: str | None = Field(default=None, max_length=1000)
    review_text: str = Field(min_length=1)
    star_rating: Decimal | None = Field(default=None, ge=0)
    rating_scale: Decimal = Field(default=Decimal("5"), gt=0)
    rating_evidence_type: RatingEvidenceType
    rating_evidence_notes: str | None = Field(default=None, max_length=1000)
    review_date: date | None = None
    collected_at: datetime
    is_incentivized: bool | None = None
    is_verified_purchase: bool | None = None
    helpful_vote_count: int | None = Field(default=None, ge=0)
    raw_metadata: dict[str, Any] = Field(default_factory=dict)

    @field_validator("listing_url", "review_url")
    @classmethod
    def validate_public_url(cls, value: str) -> str:
        parts = urlsplit(value)
        if parts.scheme != "https" or not parts.hostname:
            raise ValueError("review and listing URLs must be absolute HTTPS URLs")
        if parts.username or parts.password:
            raise ValueError("review and listing URLs must not contain credentials")
        return value

    @model_validator(mode="after")
    def validate_rating_evidence(self) -> "CollectedReview":
        if self.star_rating is None:
            if self.rating_evidence_type != RatingEvidenceType.MISSING:
                raise ValueError("a missing rating must use rating_evidence_type=missing")
        else:
            if self.star_rating > self.rating_scale:
                raise ValueError("star_rating cannot exceed rating_scale")
            if self.rating_evidence_type == RatingEvidenceType.MISSING:
                raise ValueError("a present rating cannot use rating_evidence_type=missing")
        if (
            self.rating_evidence_type == RatingEvidenceType.CALCULATED
            and not self.rating_evidence_notes
        ):
            raise ValueError("calculated ratings require rating_evidence_notes")
        return self

    @property
    def identity_tokens(self) -> tuple[str, ...]:
        tokens: list[str] = []
        for value in self.model_sku.split("/"):
            normalized = normalize_identifier(value)
            if normalized and normalized not in tokens:
                tokens.append(normalized)
        if len(tokens) == 1:
            bundled = re.fullmatch(r"(\d{6,})-([A-Z]+\d+)-(\d+)", tokens[0])
            if bundled:
                for value in bundled.group(1, 2):
                    if value not in tokens:
                        tokens.append(value)
        return tuple(tokens)

    @property
    def review_fingerprint(self) -> bytes:
        if self.external_review_id:
            material = f"{self.canonical_source_name.casefold()}|external|{self.external_review_id}"
        else:
            stable_text = "|".join(
                (
                    self.canonical_source_name.casefold(),
                    self.listing_url,
                    self.model_sku.casefold(),
                    _fingerprint_text(self.reviewer_display_name),
                    self.review_date.isoformat() if self.review_date else "",
                    _fingerprint_text(self.review_title),
                    _fingerprint_text(self.review_text),
                    str(self.star_rating) if self.star_rating is not None else "",
                )
            )
            material = stable_text
        return hashlib.sha256(material.encode("utf-8")).digest()

    @property
    def primary_model_number(self) -> str | None:
        return self.identity_tokens[0] if self.identity_tokens else None

    @property
    def secondary_sku(self) -> str | None:
        return self.identity_tokens[1] if len(self.identity_tokens) > 1 else None


def _fingerprint_text(value: str | None) -> str:
    normalized = _SPACE.sub(" ", value or "").strip().casefold()
    return _FINGERPRINT_NOISE.sub(" ", normalized).strip()
