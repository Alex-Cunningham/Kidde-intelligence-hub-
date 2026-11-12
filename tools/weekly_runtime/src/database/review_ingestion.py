from __future__ import annotations

import json
import logging
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any, Iterable

import pyodbc

from config.settings import Settings
from src.database.connection import AzureSqlConnectionFactory
from src.database.evidence_repository import EvidenceRepository
from src.database.repository import HubRepository
from src.models.evidence import ReviewSkuMapping, ReviewSkuMappingStatus
from src.models.reviews import CollectedReview
from src.models.portfolio import GovernedReviewBatchContract
from src.database.portfolio_repository import PortfolioRepository
from src.processing.failure_reporting import sanitize_error_message
from src.processing.normalization import normalize_identifier


LOGGER = logging.getLogger(__name__)


class ReviewEvidenceConflict(RuntimeError):
    pass


@dataclass(frozen=True)
class SkuCandidate:
    product_sku_id: int
    product_id: int
    identifiers: tuple[str, ...]


@dataclass(frozen=True)
class GovernedDestinationListingIdentity:
    """Destination retailer identity, independent of any review-level SKU attribution."""

    retailer_item_id: str
    listing_url: str
    listing_title: str
    brand_name: str
    canonical_product_sku_id: int


@dataclass(frozen=True)
class ReviewMappingDecision:
    mapping_status: ReviewSkuMappingStatus
    product_sku_id: int | None
    confidence_score: Decimal | None
    rationale: str


@dataclass(frozen=True)
class ReviewIdentityResolution:
    source_id: int
    product_id: int | None
    listing_id: int | None
    mapping_decisions: tuple[ReviewMappingDecision, ...]
    product_created: bool = False
    sku_created: bool = False
    listing_created: bool = False


@dataclass(frozen=True)
class ReviewPersistenceResult:
    review_id: int
    review_action: str
    mapping_actions: tuple[str, ...]
    mapping_statuses: tuple[str, ...]
    product_created: bool
    sku_created: bool
    listing_created: bool


@dataclass(frozen=True)
class ReviewIngestionFailure:
    source: str
    model_sku: str
    review_url: str
    error_type: str
    message: str


@dataclass(frozen=True)
class ReviewIngestionSummary:
    records_processed: int
    reviews_inserted: int
    reviews_reused: int
    exact_mappings: int
    candidate_mappings: int
    ambiguous_mappings: int
    rejected_cross_variant_mappings: int
    mappings_inserted: int
    mappings_reused: int
    products_created: int
    skus_created: int
    listings_created: int
    records_failed: int
    collection_run_ids: tuple[int, ...]
    failures: tuple[ReviewIngestionFailure, ...]


class ReviewIngestionRepository:
    def __init__(
        self,
        hub_repository: HubRepository | None = None,
        evidence_repository: EvidenceRepository | None = None,
    ) -> None:
        self.hub_repository = hub_repository or HubRepository()
        self.evidence_repository = evidence_repository or EvidenceRepository()

    def ingest_review(
        self,
        cursor: pyodbc.Cursor,
        review: CollectedReview,
        collection_run_id: int,
        *,
        destination_identity: GovernedDestinationListingIdentity | None = None,
    ) -> ReviewPersistenceResult:
        source_id = self.hub_repository.resolve_source(cursor, review.canonical_source_name)
        identity = self.resolve_identity(
            cursor, review, source_id=source_id, collection_run_id=collection_run_id,
            destination_identity=destination_identity,
        )
        review_id, review_action = self._insert_or_reuse_review(
            cursor,
            review,
            source_id=source_id,
            listing_id=identity.listing_id,
            collection_run_id=collection_run_id,
        )
        mapping_actions = tuple(
            self._insert_or_reuse_mapping(cursor, review_id, decision)
            for decision in identity.mapping_decisions
        )
        return ReviewPersistenceResult(
            review_id=review_id,
            review_action=review_action,
            mapping_actions=mapping_actions,
            mapping_statuses=tuple(
                decision.mapping_status.value for decision in identity.mapping_decisions
            ),
            product_created=identity.product_created,
            sku_created=identity.sku_created,
            listing_created=identity.listing_created,
        )

    def resolve_identity(
        self,
        cursor: pyodbc.Cursor,
        review: CollectedReview,
        *,
        source_id: int,
        collection_run_id: int,
        destination_identity: GovernedDestinationListingIdentity | None = None,
    ) -> ReviewIdentityResolution:
        brand_id = self.hub_repository.resolve_brand(cursor, review.brand_name)
        listing = (
            self._find_listing_by_source_identity(
                cursor, source_id, destination_identity.retailer_item_id,
                destination_identity.listing_url,
            )
            if destination_identity is not None else
            self._find_listing(cursor, source_id, review.listing_url)
        )
        if destination_identity is not None and listing is None:
            raise ReviewEvidenceConflict("governed destination listing was not materialized")
        if listing is not None and listing[2] != brand_id:
            raise ReviewEvidenceConflict(
                "existing source listing belongs to a different review brand"
            )
        governed_batch = bool(review.raw_metadata.get("review_batch_key"))
        canonical_sku_id = review.raw_metadata.get("canonical_product_sku_id")
        requested_status = review.raw_metadata.get("mapping_status")
        if governed_batch and canonical_sku_id is not None:
            candidates = self._canonical_sku_candidate(
                cursor, brand_id, int(canonical_sku_id)
            )
        elif governed_batch:
            candidates = self._sku_alias_candidates(
                cursor, brand_id, source_id, review.identity_tokens
            )
        else:
            candidates = self._sku_candidates(cursor, brand_id, review.identity_tokens)
        if governed_batch:
            decisions = self._governed_mapping_decisions(
                requested_status,
                candidates,
                # Review attribution is deliberately independent of the destination
                # listing product/SKU. Explicit cross-variant evidence is governed
                # by the batch and must not mutate or be rejected by the listing.
                listing_product_id=None if destination_identity is not None else (listing[1] if listing else None),
                confidence=review.raw_metadata.get("mapping_confidence"),
            )
        else:
            decisions = decide_review_sku_mappings(
                review.identity_tokens,
                candidates,
                listing_product_id=listing[1] if listing else None,
            )
        product_created = sku_created = listing_created = False

        if governed_batch and destination_identity is not None:
            return ReviewIdentityResolution(
                source_id=source_id,
                product_id=listing[1],
                listing_id=listing[0],
                mapping_decisions=decisions,
            )

        if listing and any(
            decision.mapping_status == ReviewSkuMappingStatus.REJECTED_CROSS_VARIANT
            for decision in decisions
        ):
            return ReviewIdentityResolution(
                source_id=source_id,
                product_id=listing[1],
                listing_id=listing[0],
                mapping_decisions=decisions,
            )

        exact = [
            decision
            for decision in decisions
            if decision.mapping_status == ReviewSkuMappingStatus.EXACT
        ]
        if exact:
            product_id = next(
                candidate.product_id
                for candidate in candidates
                if candidate.product_sku_id == exact[0].product_sku_id
            )
        elif not candidates and not governed_batch:
            if listing is not None:
                product_id = listing[1]
            else:
                product_id, product_created = self._resolve_or_create_product(
                    cursor, review, brand_id
                )
            sku_id = self._create_sku(cursor, product_id, review)
            sku_created = True
            decisions = (
                ReviewMappingDecision(
                    ReviewSkuMappingStatus.EXACT,
                    sku_id,
                    Decimal("1.0000"),
                    "Exact identity from governed model/SKU evidence.",
                ),
            )
        else:
            product_ids = {candidate.product_id for candidate in candidates}
            product_id = next(iter(product_ids)) if len(product_ids) == 1 else None

        if listing is None and product_id is not None:
            listing_id = self._create_listing(
                cursor, product_id, source_id, review, collection_run_id
            )
            listing_created = True
        else:
            listing_id = listing[0] if listing else None
        exact_decisions = [
            decision
            for decision in decisions
            if decision.mapping_status == ReviewSkuMappingStatus.EXACT
            and decision.product_sku_id is not None
        ]
        if listing_id is not None and product_id is not None and exact_decisions:
            intended_sku_id = int(exact_decisions[0].product_sku_id)
            primary_sku = self._confirmed_primary_listing_sku(cursor, listing_id)
            if primary_sku is not None and primary_sku != intended_sku_id:
                decisions = (
                    ReviewMappingDecision(
                        ReviewSkuMappingStatus.REJECTED_CROSS_VARIANT,
                        intended_sku_id,
                        Decimal("1.0000"),
                        "Exact SKU evidence conflicts with the listing's confirmed primary SKU.",
                    ),
                )
            elif primary_sku is None:
                self._upsert_listing_sku_mapping(
                    cursor,
                    listing_id=listing_id,
                    product_sku_id=intended_sku_id,
                    product_id=product_id,
                    source_id=source_id,
                    collection_run_id=collection_run_id,
                )
        return ReviewIdentityResolution(
            source_id=source_id,
            product_id=product_id,
            listing_id=listing_id,
            mapping_decisions=decisions,
            product_created=product_created,
            sku_created=sku_created,
            listing_created=listing_created,
        )

    def _canonical_sku_candidate(
        self, cursor: pyodbc.Cursor, brand_id: int, product_sku_id: int
    ) -> tuple[SkuCandidate, ...]:
        rows = cursor.execute(
            """
            SELECT ps.product_sku_id, ps.product_id, ps.model_number,
                   ps.manufacturer_sku, ps.gtin, ps.internal_sku
            FROM dbo.product_skus AS ps
            INNER JOIN dbo.products AS p ON p.product_id = ps.product_id
            WHERE ps.product_sku_id = ? AND p.brand_id = ? AND ps.is_active_record = 1
            """,
            product_sku_id,
            brand_id,
        ).fetchall()
        return tuple(
            SkuCandidate(
                int(row[0]),
                int(row[1]),
                tuple(
                    value
                    for value in (normalize_identifier(item) for item in row[2:6])
                    if value
                ),
            )
            for row in rows
            if int(row[0]) == product_sku_id
        )

    def _sku_alias_candidates(
        self,
        cursor: pyodbc.Cursor,
        brand_id: int,
        source_id: int,
        identity_tokens: tuple[str, ...],
    ) -> tuple[SkuCandidate, ...]:
        if not identity_tokens:
            return ()
        placeholders = ", ".join("?" for _ in identity_tokens)
        rows = cursor.execute(
            f"""
            SELECT DISTINCT ps.product_sku_id, ps.product_id, ps.model_number,
                   ps.manufacturer_sku, ps.gtin, ps.internal_sku
            FROM dbo.sku_identifiers AS si
            INNER JOIN dbo.product_skus AS ps ON ps.product_sku_id = si.product_sku_id
            INNER JOIN dbo.products AS p ON p.product_id = ps.product_id
            WHERE p.brand_id = ? AND ps.is_active_record = 1
              AND si.mapping_status = 'confirmed'
              AND (si.source_id IS NULL OR si.source_id = ?)
              AND si.normalized_value IN ({placeholders})
            """,
            brand_id,
            source_id,
            *identity_tokens,
        ).fetchall()
        return tuple(
            SkuCandidate(
                int(row[0]),
                int(row[1]),
                tuple(
                    value
                    for value in (normalize_identifier(item) for item in row[2:6])
                    if value
                ),
            )
            for row in rows
        )

    def _governed_mapping_decisions(
        self,
        requested_status: str | None,
        candidates: tuple[SkuCandidate, ...],
        *,
        listing_product_id: int | None,
        confidence: str | None,
    ) -> tuple[ReviewMappingDecision, ...]:
        status = ReviewSkuMappingStatus(requested_status or "candidate")
        score = Decimal(confidence) if confidence is not None else None
        if status == ReviewSkuMappingStatus.POOLED_VARIANT_AMBIGUOUS:
            return (ReviewMappingDecision(status, None, score, "Governed batch retained an ambiguous SKU mapping."),)
        if not candidates:
            return (
                ReviewMappingDecision(
                    ReviewSkuMappingStatus.POOLED_VARIANT_AMBIGUOUS,
                    None,
                    score,
                    "Governed batch identity did not resolve to a canonical SKU.",
                ),
            )
        eligible = tuple(
            candidate
            for candidate in candidates
            if listing_product_id is None or candidate.product_id == listing_product_id
        )
        if not eligible:
            return tuple(
                ReviewMappingDecision(
                    ReviewSkuMappingStatus.REJECTED_CROSS_VARIANT,
                    candidate.product_sku_id,
                    score,
                    "Governed SKU conflicts with the existing listing product.",
                )
                for candidate in candidates
            )
        if status == ReviewSkuMappingStatus.EXACT and len(eligible) != 1:
            raise ReviewEvidenceConflict("governed exact SKU mapping did not resolve uniquely")
        effective_status = status if status != ReviewSkuMappingStatus.REJECTED_CROSS_VARIANT else ReviewSkuMappingStatus.REJECTED_CROSS_VARIANT
        return tuple(
            ReviewMappingDecision(
                effective_status,
                candidate.product_sku_id,
                score,
                "Mapping status supplied by the governed review batch.",
            )
            for candidate in eligible
        )

    def _confirmed_primary_listing_sku(
        self, cursor: pyodbc.Cursor, listing_id: int
    ) -> int | None:
        row = cursor.execute(
            """
            SELECT product_sku_id
            FROM dbo.product_listing_skus WITH (UPDLOCK, HOLDLOCK)
            WHERE listing_id = ? AND is_primary = 1 AND mapping_status = 'confirmed'
            """,
            listing_id,
        ).fetchone()
        return int(row[0]) if row is not None else None

    def _upsert_listing_sku_mapping(
        self,
        cursor: pyodbc.Cursor,
        *,
        listing_id: int,
        product_sku_id: int,
        product_id: int,
        source_id: int,
        collection_run_id: int,
    ) -> None:
        existing = cursor.execute(
            """
            SELECT TOP (1) mapping_status, is_primary
            FROM dbo.product_listing_skus WITH (UPDLOCK, HOLDLOCK)
            WHERE listing_id = ? AND product_sku_id = ?
            """,
            listing_id,
            product_sku_id,
        ).fetchone()
        if existing is not None:
            cursor.execute(
                """
                UPDATE dbo.product_listing_skus
                SET is_primary = 1, mapping_status = 'confirmed',
                    confidence_score = 1.0000, collection_run_id = ?,
                    mapping_notes = 'Exact identity from approved reviewed evidence',
                    mapped_by = 'reviewed_evidence_ingestion/1.0.0',
                    updated_at = SYSUTCDATETIME()
                WHERE listing_id = ? AND product_sku_id = ?
                """,
                collection_run_id,
                listing_id,
                product_sku_id,
            )
            return
        cursor.execute(
            """
            INSERT INTO dbo.product_listing_skus
                (listing_id, product_sku_id, product_id, source_id, is_primary,
                 mapping_status, confidence_score, collection_run_id,
                 mapping_notes, mapped_by)
            VALUES (?, ?, ?, ?, 1, 'confirmed', 1.0000, ?,
                    'Exact identity from approved reviewed evidence',
                    'reviewed_evidence_ingestion/1.0.0')
            """,
            listing_id,
            product_sku_id,
            product_id,
            source_id,
            collection_run_id,
        )

    def _find_listing(
        self, cursor: pyodbc.Cursor, source_id: int, listing_url: str
    ) -> tuple[int, int, int] | None:
        rows = cursor.execute(
            """
            SELECT pl.listing_id, pl.product_id, p.brand_id
            FROM dbo.product_listings AS pl WITH (UPDLOCK, HOLDLOCK)
            INNER JOIN dbo.products AS p ON p.product_id = pl.product_id
            WHERE pl.source_id = ?
              AND pl.listing_url_hash = HASHBYTES('SHA2_256', CONVERT(nvarchar(max), ?))
            """,
            source_id,
            listing_url,
        ).fetchall()
        identities = {(int(row[0]), int(row[1]), int(row[2])) for row in rows}
        if len(identities) > 1:
            raise ReviewEvidenceConflict("one source URL resolves to multiple listings")
        return next(iter(identities)) if identities else None

    def _find_listing_by_source_identity(
        self, cursor: pyodbc.Cursor, source_id: int, retailer_item_id: str, listing_url: str
    ) -> tuple[int, int, int] | None:
        rows = cursor.execute(
            """
            SELECT DISTINCT pl.listing_id,pl.product_id,p.brand_id
            FROM dbo.product_listings pl WITH (UPDLOCK,HOLDLOCK)
            JOIN dbo.products p ON p.product_id=pl.product_id
            WHERE pl.source_id=? AND
              (pl.source_product_id=? OR pl.listing_url_hash=HASHBYTES('SHA2_256',CONVERT(nvarchar(max),?)))
            """,
            source_id, retailer_item_id, listing_url,
        ).fetchall()
        identities = {(int(row[0]), int(row[1]), int(row[2])) for row in rows}
        if len(identities) > 1:
            raise ReviewEvidenceConflict("retailer item ID and destination URL resolve to different listings")
        return next(iter(identities)) if identities else None

    def ensure_governed_destination_listing(
        self,
        cursor: pyodbc.Cursor,
        *,
        source_id: int,
        identity: GovernedDestinationListingIdentity,
        collection_run_id: int,
        observed_at: datetime,
    ) -> tuple[int, bool, bool]:
        brand_id = self.hub_repository.resolve_brand(cursor, identity.brand_name)
        candidates = self._canonical_sku_candidate(cursor, brand_id, identity.canonical_product_sku_id)
        if len(candidates) != 1:
            raise ReviewEvidenceConflict("governed destination SKU did not resolve uniquely")
        expected_product_id = candidates[0].product_id
        listing = self._find_listing_by_source_identity(
            cursor, source_id, identity.retailer_item_id, identity.listing_url
        )
        listing_created = bridge_created = False
        if listing is None:
            row = cursor.execute(
                """SET NOCOUNT ON; INSERT INTO dbo.product_listings
                   (product_id,source_id,source_product_id,listing_url,listing_title,
                    availability_status,first_seen_at,last_seen_at)
                   VALUES (?,?,?,?,?,'unknown',?,?);
                   SELECT CAST(SCOPE_IDENTITY() AS BIGINT);""",
                expected_product_id, source_id, identity.retailer_item_id,
                identity.listing_url, identity.listing_title,
                _as_utc_naive(observed_at), _as_utc_naive(observed_at),
            ).fetchone()
            listing_id = int(row[0])
            listing_created = True
        else:
            listing_id, actual_product_id, actual_brand_id = listing
            if actual_product_id != expected_product_id or actual_brand_id != brand_id:
                raise ReviewEvidenceConflict("existing destination listing has conflicting governed product identity")
            current = cursor.execute(
                "SELECT source_product_id,listing_url FROM dbo.product_listings WHERE listing_id=?",
                listing_id,
            ).fetchone()
            if str(current[0] or "") != identity.retailer_item_id or str(current[1]) != identity.listing_url:
                raise ReviewEvidenceConflict("existing destination listing requires governed identity remediation")
        bridges = cursor.execute(
            """SELECT product_sku_id FROM dbo.product_listing_skus WITH (UPDLOCK,HOLDLOCK)
               WHERE listing_id=? AND is_primary=1 AND mapping_status='confirmed'""",
            listing_id,
        ).fetchall()
        primary_skus = {int(row[0]) for row in bridges}
        if primary_skus and primary_skus != {identity.canonical_product_sku_id}:
            raise ReviewEvidenceConflict("existing destination listing has an incorrect confirmed primary SKU")
        if not primary_skus:
            self._upsert_listing_sku_mapping(
                cursor, listing_id=listing_id,
                product_sku_id=identity.canonical_product_sku_id,
                product_id=expected_product_id, source_id=source_id,
                collection_run_id=collection_run_id,
            )
            bridge_created = True
        return listing_id, listing_created, bridge_created

    def _sku_candidates(
        self, cursor: pyodbc.Cursor, brand_id: int, identity_tokens: tuple[str, ...]
    ) -> tuple[SkuCandidate, ...]:
        if not identity_tokens:
            return ()
        placeholders = ", ".join("?" for _ in identity_tokens)
        rows = cursor.execute(
            f"""
            SELECT ps.product_sku_id, ps.product_id, ps.model_number,
                   ps.manufacturer_sku, ps.gtin, ps.internal_sku
            FROM dbo.product_skus AS ps
            INNER JOIN dbo.products AS p ON p.product_id = ps.product_id
            WHERE p.brand_id = ? AND ps.is_active_record = 1
              AND (ps.model_number IN ({placeholders})
                   OR ps.manufacturer_sku IN ({placeholders})
                   OR ps.gtin IN ({placeholders})
                   OR ps.internal_sku IN ({placeholders}))
            """,
            brand_id,
            *identity_tokens,
            *identity_tokens,
            *identity_tokens,
            *identity_tokens,
        ).fetchall()
        requested = set(identity_tokens)
        candidates: list[SkuCandidate] = []
        for row in rows:
            identifiers = tuple(
                normalized
                for normalized in (normalize_identifier(value) for value in row[2:6])
                if normalized
            )
            if requested.intersection(identifiers):
                candidates.append(SkuCandidate(int(row[0]), int(row[1]), identifiers))
        return tuple(candidates)

    def _resolve_or_create_product(
        self, cursor: pyodbc.Cursor, review: CollectedReview, brand_id: int
    ) -> tuple[int, bool]:
        rows = cursor.execute(
            """
            SELECT product_id
            FROM dbo.products WITH (UPDLOCK, HOLDLOCK)
            WHERE brand_id = ? AND product_name = ?
            """,
            brand_id,
            review.product_name,
        ).fetchall()
        ids = {int(row[0]) for row in rows}
        if len(ids) > 1:
            raise ReviewEvidenceConflict(
                "reviewed product name resolves to multiple canonical products"
            )
        if ids:
            return next(iter(ids)), False
        if not review.category_name:
            raise ReviewEvidenceConflict("category is required to create reviewed product identity")
        category_id = self.hub_repository.resolve_category(cursor, review.category_name)
        row = cursor.execute(
            """
            SET NOCOUNT ON;
            INSERT INTO dbo.products
                (brand_id, category_id, product_name, model_number,
                 product_url, lifecycle_status)
            VALUES (?, ?, ?, ?, ?, 'unknown');
            SELECT CAST(SCOPE_IDENTITY() AS BIGINT);
            """,
            brand_id,
            category_id,
            review.product_name,
            review.primary_model_number,
            str(review.raw_metadata.get("panel_product_url") or review.listing_url),
        ).fetchone()
        if row is None:
            raise RuntimeError("reviewed product insert did not return an ID")
        return int(row[0]), True

    def _create_sku(
        self, cursor: pyodbc.Cursor, product_id: int, review: CollectedReview
    ) -> int:
        row = cursor.execute(
            """
            SET NOCOUNT ON;
            INSERT INTO dbo.product_skus
                (product_id, model_number, manufacturer_sku,
                 lifecycle_status, is_currently_sold)
            VALUES (?, ?, ?, 'unknown', NULL);
            SELECT CAST(SCOPE_IDENTITY() AS BIGINT);
            """,
            product_id,
            review.primary_model_number,
            review.secondary_sku,
        ).fetchone()
        if row is None:
            raise RuntimeError("reviewed SKU insert did not return an ID")
        return int(row[0])

    def _create_listing(
        self,
        cursor: pyodbc.Cursor,
        product_id: int,
        source_id: int,
        review: CollectedReview,
        collection_run_id: int,
    ) -> int:
        del collection_run_id  # listings have no collection-run column in migration 001
        observed_at = _as_utc_naive(review.collected_at)
        row = cursor.execute(
            """
            SET NOCOUNT ON;
            INSERT INTO dbo.product_listings
                (product_id, source_id, listing_url, listing_title,
                 availability_status, first_seen_at, last_seen_at)
            VALUES (?, ?, ?, ?, 'unknown', ?, ?);
            SELECT CAST(SCOPE_IDENTITY() AS BIGINT);
            """,
            product_id,
            source_id,
            review.listing_url,
            review.product_name,
            observed_at,
            observed_at,
        ).fetchone()
        if row is None:
            raise RuntimeError("review source listing insert did not return an ID")
        return int(row[0])

    def _insert_or_reuse_review(
        self,
        cursor: pyodbc.Cursor,
        review: CollectedReview,
        *,
        source_id: int,
        listing_id: int | None,
        collection_run_id: int,
    ) -> tuple[int, str]:
        rows = cursor.execute(
            """
            SELECT review_id, listing_id, star_rating, rating_evidence_type,
                   review_text, review_date
            FROM dbo.reviews WITH (UPDLOCK, HOLDLOCK)
            WHERE source_id = ?
              AND ((? IS NOT NULL AND external_review_id = ?)
                   OR review_fingerprint = ?)
            """,
            source_id,
            review.external_review_id,
            review.external_review_id,
            review.review_fingerprint,
        ).fetchall()
        ids = {int(row[0]) for row in rows}
        if len(ids) > 1:
            raise ReviewEvidenceConflict(
                "source review ID and fingerprint resolve to different reviews"
            )
        if rows:
            row = rows[0]
            existing_rating = Decimal(row[2]) if row[2] is not None else None
            if (
                (row[1] is not None and listing_id is not None and int(row[1]) != listing_id)
                or existing_rating != review.star_rating
                or str(row[3]) != review.rating_evidence_type.value
                or str(row[4] or "") != (review.review_text or "")
                or row[5] != review.review_date
            ):
                raise ReviewEvidenceConflict(
                    "existing review natural key has conflicting immutable evidence"
                )
            return int(row[0]), "reused"
        row = cursor.execute(
            """
            SET NOCOUNT ON;
            INSERT INTO dbo.reviews
                (source_id, listing_id, external_review_id, source_product_reference,
                 review_fingerprint, star_rating, rating_scale, rating_evidence_type,
                 rating_evidence_notes, review_title, review_text, review_date,
                 reviewer_display_name, is_verified_purchase, is_incentivized,
                 helpful_vote_count, review_url, collection_run_id, collected_at,
                 raw_metadata_json)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
            SELECT CAST(SCOPE_IDENTITY() AS BIGINT);
            """,
            source_id,
            listing_id,
            review.external_review_id,
            review.model_sku,
            review.review_fingerprint,
            review.star_rating,
            review.rating_scale,
            review.rating_evidence_type.value,
            review.rating_evidence_notes,
            review.review_title,
            review.review_text,
            review.review_date,
            review.reviewer_display_name,
            review.is_verified_purchase,
            review.is_incentivized,
            review.helpful_vote_count,
            review.review_url,
            collection_run_id,
            _as_utc_naive(review.collected_at),
            json.dumps(review.raw_metadata, ensure_ascii=False),
        ).fetchone()
        if row is None:
            raise RuntimeError("review insert did not return an ID")
        return int(row[0]), "inserted"

    def _insert_or_reuse_mapping(
        self,
        cursor: pyodbc.Cursor,
        review_id: int,
        decision: ReviewMappingDecision,
    ) -> str:
        row = cursor.execute(
            """
            SELECT TOP (1) review_sku_mapping_id
            FROM dbo.review_sku_mappings WITH (UPDLOCK, HOLDLOCK)
            WHERE review_id = ? AND mapping_status = ?
              AND ((product_sku_id = ?) OR (product_sku_id IS NULL AND ? IS NULL))
            """,
            review_id,
            decision.mapping_status.value,
            decision.product_sku_id,
            decision.product_sku_id,
        ).fetchone()
        if row is not None:
            return "reused"
        if decision.mapping_status == ReviewSkuMappingStatus.EXACT:
            conflicting = cursor.execute(
                """
                SELECT TOP (1) product_sku_id
                FROM dbo.review_sku_mappings WITH (UPDLOCK, HOLDLOCK)
                WHERE review_id = ? AND mapping_status = 'exact'
                """,
                review_id,
            ).fetchone()
            if conflicting is not None:
                raise ReviewEvidenceConflict(
                    "review already has a different exact SKU mapping"
                )
        self.evidence_repository.insert_review_sku_mapping(
            cursor,
            ReviewSkuMapping(
                review_id=review_id,
                product_sku_id=decision.product_sku_id,
                mapping_status=decision.mapping_status,
                confidence_score=decision.confidence_score,
                mapping_rationale=decision.rationale,
                mapped_by="reviewed_evidence_ingestion/1.0.0",
            ),
        )
        return "inserted"


class ReviewEvidenceIngestionService:
    def __init__(
        self,
        settings: Settings,
        repository: ReviewIngestionRepository | None = None,
        hub_repository: HubRepository | None = None,
    ) -> None:
        if not settings.allow_azure_sql_writes:
            raise PermissionError(
                "Azure SQL writes are disabled. Set ALLOW_AZURE_SQL_WRITES=true only after reviewing the dry run."
            )
        self.connection_factory = AzureSqlConnectionFactory(settings)
        self.repository = repository or ReviewIngestionRepository()
        self.hub_repository = hub_repository or HubRepository()
        self.portfolio_repository = PortfolioRepository(self.hub_repository)

    def ingest(
        self,
        reviews: Iterable[CollectedReview],
        *,
        batch_key: str = "governed_review_batch",
        collector_version: str = "2.0.0",
        governed_batch: GovernedReviewBatchContract | None = None,
        destination_listings: dict[str, GovernedDestinationListingIdentity] | None = None,
    ) -> ReviewIngestionSummary:
        review_list = list(reviews)
        if governed_batch is not None:
            return self._ingest_governed_atomic(
                review_list,
                batch_key=batch_key,
                collector_version=collector_version,
                governed_batch=governed_batch,
                destination_listings=destination_listings or {},
            )
        grouped: dict[str, list[CollectedReview]] = defaultdict(list)
        for review in review_list:
            grouped[review.canonical_source_name].append(review)
        counters: Counter[str] = Counter()
        failures: list[ReviewIngestionFailure] = []
        run_ids: list[int] = []
        with self.connection_factory.connect() as connection:
            cursor = connection.cursor()
            for source_name, source_reviews in sorted(grouped.items()):
                source_id = self.hub_repository.resolve_source(cursor, source_name)
                run_id = self.hub_repository.start_run(
                    cursor,
                    source_id,
                    f"review_batch:{batch_key}"[:200],
                    collector_version,
                )
                connection.commit()
                run_ids.append(run_id)
                review_batch_id: int | None = None
                dataset_id: int | None = None
                batch_items = {}
                if governed_batch is not None:
                    review_batch_id, dataset_id = self.portfolio_repository.start_review_batch(
                        cursor,
                        governed_batch,
                        source_id=source_id,
                        collection_run_id=run_id,
                    )
                    batch_items = {item.review_key: (index, item) for index, item in enumerate(governed_batch.reviews, start=1)}
                    connection.commit()
                source_failed = 0
                source_failure_messages: list[str] = []
                for review in source_reviews:
                    counters["records_processed"] += 1
                    try:
                        result = self.repository.ingest_review(cursor, review, run_id)
                        if review_batch_id is not None:
                            batch_review_key = str(review.raw_metadata.get("batch_review_key") or "")
                            if batch_review_key not in batch_items:
                                raise ReviewEvidenceConflict("review is not a member of the governed batch")
                            ordinal, batch_item = batch_items[batch_review_key]
                            effective_status = (
                                result.mapping_statuses[0]
                                if len(set(result.mapping_statuses)) == 1
                                else ReviewSkuMappingStatus.POOLED_VARIANT_AMBIGUOUS.value
                            )
                            effective_confidence = (
                                batch_item.mapping_confidence
                                if effective_status == batch_item.mapping_status.value
                                else None
                            )
                            self.portfolio_repository.link_batch_review(
                                cursor,
                                review_batch_id=review_batch_id,
                                dataset_id=dataset_id,
                                review_id=result.review_id,
                                item=batch_item,
                                input_ordinal=ordinal,
                                effective_mapping_status=effective_status,
                                effective_mapping_confidence=effective_confidence,
                            )
                        connection.commit()
                    except Exception as exc:
                        connection.rollback()
                        source_failed += 1
                        counters["records_failed"] += 1
                        message = sanitize_error_message(str(exc))
                        source_failure_messages.append(message)
                        failures.append(
                            ReviewIngestionFailure(
                                review.source_name,
                                review.model_sku,
                                review.review_url,
                                type(exc).__name__,
                                message,
                            )
                        )
                        LOGGER.error(
                            "Review ingestion failed for %s %s: %s",
                            review.source_name,
                            review.model_sku,
                            message,
                        )
                        continue
                    counters[f"reviews_{result.review_action}"] += 1
                    counters["products_created"] += result.product_created
                    counters["skus_created"] += result.sku_created
                    counters["listings_created"] += result.listing_created
                    for action in result.mapping_actions:
                        counters[f"mappings_{action}"] += 1
                    for status in result.mapping_statuses:
                        counters[f"mapping_{status}"] += 1
                succeeded = len(source_reviews) - source_failed
                status = "succeeded" if source_failed == 0 else "partial" if succeeded else "failed"
                self.hub_repository.complete_run(
                    cursor,
                    run_id,
                    status,
                    len(source_reviews),
                    succeeded,
                    source_failed,
                    "; ".join(source_failure_messages) or None,
                )
                if review_batch_id is not None:
                    self.portfolio_repository.complete_review_batch(
                        cursor,
                        review_batch_id,
                        "ingested" if source_failed == 0 else "partial" if succeeded else "rejected",
                    )
                connection.commit()
        return ReviewIngestionSummary(
            records_processed=counters["records_processed"],
            reviews_inserted=counters["reviews_inserted"],
            reviews_reused=counters["reviews_reused"],
            exact_mappings=counters["mapping_exact"],
            candidate_mappings=counters["mapping_candidate"],
            ambiguous_mappings=counters["mapping_pooled_variant_ambiguous"],
            rejected_cross_variant_mappings=counters[
                "mapping_rejected_cross_variant"
            ],
            mappings_inserted=counters["mappings_inserted"],
            mappings_reused=counters["mappings_reused"],
            products_created=counters["products_created"],
            skus_created=counters["skus_created"],
            listings_created=counters["listings_created"],
            records_failed=counters["records_failed"],
            collection_run_ids=tuple(run_ids),
            failures=tuple(failures),
        )

    def _ingest_governed_atomic(
        self,
        reviews: list[CollectedReview],
        *,
        batch_key: str,
        collector_version: str,
        governed_batch: GovernedReviewBatchContract,
        destination_listings: dict[str, GovernedDestinationListingIdentity],
    ) -> ReviewIngestionSummary:
        """Persist one governed batch with exactly one final commit.

        Any exception rolls back the run, batch, listings, reviews, mappings,
        bridges, and memberships together. Existing identical batches reuse
        their original run and natural keys without creating a new attempt.
        """
        grouped: dict[str, list[CollectedReview]] = defaultdict(list)
        for review in reviews:
            grouped[review.canonical_source_name].append(review)
        counters: Counter[str] = Counter()
        run_ids: list[int] = []
        with self.connection_factory.connect() as connection:
            try:
                cursor = connection.cursor()
                for source_name, source_reviews in sorted(grouped.items()):
                    source_id = self.hub_repository.resolve_source(cursor, source_name)
                    existing_batch = cursor.execute(
                        "SELECT collection_run_id FROM dbo.review_batches WHERE batch_key=?",
                        batch_key,
                    ).fetchone()
                    new_run = existing_batch is None
                    run_id = (
                        self.hub_repository.start_run(
                            cursor, source_id, f"review_batch:{batch_key}"[:200], collector_version
                        )
                        if new_run else int(existing_batch[0])
                    )
                    run_ids.append(run_id)
                    review_batch_id, dataset_id = self.portfolio_repository.start_review_batch(
                        cursor, governed_batch, source_id=source_id, collection_run_id=run_id
                    )
                    batch_items = {
                        item.review_key: (index, item)
                        for index, item in enumerate(governed_batch.reviews, start=1)
                    }
                    required_items = {
                        str(review.raw_metadata.get("raw_evidence", {}).get("destination_item_id"))
                        for review in source_reviews
                    }
                    if None in required_items or "None" in required_items:
                        raise ReviewEvidenceConflict("governed review is missing destination retailer identity")
                    missing = sorted(required_items - set(destination_listings))
                    if missing:
                        raise ReviewEvidenceConflict(
                            f"destination listing manifest is missing {len(missing)} governed items"
                        )
                    for item_id in sorted(required_items):
                        _, listing_created, _ = self.repository.ensure_governed_destination_listing(
                            cursor,
                            source_id=source_id,
                            identity=destination_listings[item_id],
                            collection_run_id=run_id,
                            observed_at=governed_batch.collected_at,
                        )
                        counters["listings_created"] += listing_created

                    for review in source_reviews:
                        counters["records_processed"] += 1
                        item_id = str(review.raw_metadata["raw_evidence"]["destination_item_id"])
                        result = self.repository.ingest_review(
                            cursor, review, run_id,
                            destination_identity=destination_listings[item_id],
                        )
                        batch_review_key = str(review.raw_metadata.get("batch_review_key") or "")
                        if batch_review_key not in batch_items:
                            raise ReviewEvidenceConflict("review is not a member of the governed batch")
                        ordinal, batch_item = batch_items[batch_review_key]
                        effective_status = (
                            result.mapping_statuses[0]
                            if len(set(result.mapping_statuses)) == 1
                            else ReviewSkuMappingStatus.POOLED_VARIANT_AMBIGUOUS.value
                        )
                        if effective_status != batch_item.mapping_status.value:
                            raise ReviewEvidenceConflict(
                                "persisted review mapping differs from the governed batch disposition"
                            )
                        self.portfolio_repository.link_batch_review(
                            cursor, review_batch_id=review_batch_id, dataset_id=dataset_id,
                            review_id=result.review_id, item=batch_item, input_ordinal=ordinal,
                            effective_mapping_status=effective_status,
                            effective_mapping_confidence=batch_item.mapping_confidence,
                        )
                        counters[f"reviews_{result.review_action}"] += 1
                        for action in result.mapping_actions:
                            counters[f"mappings_{action}"] += 1
                        for status in result.mapping_statuses:
                            counters[f"mapping_{status}"] += 1
                    if new_run:
                        self.hub_repository.complete_run(
                            cursor, run_id, "succeeded", len(source_reviews),
                            len(source_reviews), 0, None,
                        )
                    self.portfolio_repository.complete_review_batch(
                        cursor, review_batch_id, "ingested"
                    )
                connection.commit()
            except Exception:
                connection.rollback()
                raise
        return ReviewIngestionSummary(
            records_processed=counters["records_processed"],
            reviews_inserted=counters["reviews_inserted"],
            reviews_reused=counters["reviews_reused"],
            exact_mappings=counters["mapping_exact"],
            candidate_mappings=counters["mapping_candidate"],
            ambiguous_mappings=counters["mapping_pooled_variant_ambiguous"],
            rejected_cross_variant_mappings=counters["mapping_rejected_cross_variant"],
            mappings_inserted=counters["mappings_inserted"],
            mappings_reused=counters["mappings_reused"],
            products_created=0,
            skus_created=0,
            listings_created=counters["listings_created"],
            records_failed=0,
            collection_run_ids=tuple(run_ids),
            failures=(),
        )


def decide_review_sku_mappings(
    identity_tokens: tuple[str, ...],
    candidates: tuple[SkuCandidate, ...],
    *,
    listing_product_id: int | None,
) -> tuple[ReviewMappingDecision, ...]:
    if listing_product_id is not None:
        matching_listing = tuple(
            candidate for candidate in candidates if candidate.product_id == listing_product_id
        )
        conflicting = tuple(
            candidate for candidate in candidates if candidate.product_id != listing_product_id
        )
        if not matching_listing and conflicting:
            return tuple(
                ReviewMappingDecision(
                    ReviewSkuMappingStatus.REJECTED_CROSS_VARIANT,
                    candidate.product_sku_id,
                    Decimal("1.0000"),
                    "Model/SKU evidence conflicts with the existing source listing product.",
                )
                for candidate in conflicting
            )
        candidates = matching_listing
    if len(candidates) == 1:
        return (
            ReviewMappingDecision(
                ReviewSkuMappingStatus.EXACT,
                candidates[0].product_sku_id,
                Decimal("1.0000"),
                "Exact approved model/SKU token matched the canonical SKU and listing product.",
            ),
        )
    if len(candidates) > 1:
        return tuple(
            ReviewMappingDecision(
                ReviewSkuMappingStatus.CANDIDATE,
                candidate.product_sku_id,
                Decimal("0.5000"),
                "Approved model/SKU evidence matches multiple canonical SKU candidates.",
            )
            for candidate in candidates
        )
    return (
        ReviewMappingDecision(
            ReviewSkuMappingStatus.POOLED_VARIANT_AMBIGUOUS,
            None,
            None,
            "No existing exact SKU match; preserve review until governed identity creation or review.",
        ),
    )


def _as_utc_naive(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value
    return value.astimezone(timezone.utc).replace(tzinfo=None)
