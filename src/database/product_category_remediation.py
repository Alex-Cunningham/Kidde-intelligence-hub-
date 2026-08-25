from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from src.processing.normalization import classify_category, normalize_identifier
from src.processing.review_evidence_loader import SOURCE_ALIASES


DATASET_ORIGIN = "preliminary_findings_2026-08-22"
CURRENT_CATEGORY = "Carbon Monoxide Alarm"
EXPECTED_CATEGORY = "Smoke + Carbon Monoxide Combo Alarm"
TARGET_MODELS = ("30CUD10 / 21031514", "30CUA10-V / 21032783")
DEFAULT_EVIDENCE = Path("exports/preliminary_findings_2026-08-22.json")


class ComboCategoryRemediationError(RuntimeError):
    pass


@dataclass(frozen=True)
class ReviewedComboProduct:
    model_sku: str
    product_name: str
    source: str
    retailer: str
    product_url: str
    specifications: dict[str, Any]
    features: tuple[str, ...]
    review_ids: tuple[str, ...]


@dataclass(frozen=True)
class ReviewedComboEvidence:
    products: dict[str, ReviewedComboProduct]
    review_rows: dict[str, dict[str, Any]]


@dataclass(frozen=True)
class ComboReviewTrace:
    dataset_review_id: str
    database_review_id: int
    source_name: str
    review_url: str | None
    listing_id: int
    listing_url: str
    product_sku_id: int
    sku_model_number: str | None
    manufacturer_sku: str | None
    product_id: int
    product_name: str
    product_model_number: str | None
    current_category: str
    expected_category: str


@dataclass(frozen=True)
class ComboProductPlan:
    product_id: int
    product_name: str
    product_model_number: str | None
    product_sku_ids: tuple[int, ...]
    sku_identifiers: tuple[str, ...]
    current_category: str
    proposed_category: str
    supporting_review_ids: tuple[str, ...]
    supporting_reviewed_evidence: dict[str, Any]


@dataclass(frozen=True)
class ComboCategoryPlan:
    products: tuple[ComboProductPlan, ...]
    reviews: tuple[ComboReviewTrace, ...]
    conflicts: tuple[str, ...]
    expected_category_id: int | None
    current_category_id: int | None

    @property
    def valid(self) -> bool:
        return not self.conflicts and len(self.products) == len(TARGET_MODELS)

    def report(self, *, mode: str, writes_enabled: bool) -> dict[str, Any]:
        return {
            "mode": mode,
            "dataset_origin": DATASET_ORIGIN,
            "affected_review_count": len(self.reviews),
            "affected_product_count": len(self.products),
            "affected_products": [asdict(row) for row in self.products],
            "review_identity_trace": [asdict(row) for row in self.reviews],
            "conflicts": list(self.conflicts),
            "plan_valid": self.valid,
            "writes_enabled": writes_enabled,
        }


def load_reviewed_combo_evidence(path: Path = DEFAULT_EVIDENCE) -> ReviewedComboEvidence:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ComboCategoryRemediationError(f"could not load reviewed evidence: {exc}") from exc

    product_rows = payload.get("product_comparison_table")
    review_rows = payload.get("review_evidence")
    if not isinstance(product_rows, list) or not isinstance(review_rows, list):
        raise ComboCategoryRemediationError("reviewed evidence arrays are missing")

    selected_products = {
        str(row.get("model_sku")): row
        for row in product_rows
        if isinstance(row, dict)
        and row.get("brand") == "Kidde"
        and row.get("model_sku") in TARGET_MODELS
    }
    if set(selected_products) != set(TARGET_MODELS):
        raise ComboCategoryRemediationError("reviewed evidence does not contain both governed targets")

    selected_reviews = {
        str(row.get("review_id")): row
        for row in review_rows
        if isinstance(row, dict)
        and row.get("brand") == "Kidde"
        and row.get("model_sku") in TARGET_MODELS
    }
    if len(selected_reviews) != 14:
        raise ComboCategoryRemediationError(
            f"expected 14 governed combo reviews, found {len(selected_reviews)}"
        )

    products: dict[str, ReviewedComboProduct] = {}
    for model_sku in TARGET_MODELS:
        row = selected_products[model_sku]
        specifications = row.get("specifications")
        sensors = str(specifications.get("sensors", "")) if isinstance(specifications, dict) else ""
        evidence_text = f"{row.get('product_name', '')} {sensors}".casefold()
        if (
            row.get("category") != "Smoke + CO Alarm"
            or "smoke" not in evidence_text
            or not any(token in evidence_text for token in ("carbon monoxide", " co"))
            or not str(row.get("product_url", "")).startswith("https://www.homedepot.com/p/")
        ):
            raise ComboCategoryRemediationError(
                f"reviewed product evidence is insufficient for {model_sku}"
            )
        model_reviews = tuple(
            sorted(
                review_id
                for review_id, review in selected_reviews.items()
                if review.get("model_sku") == model_sku
            )
        )
        if len(model_reviews) != 7:
            raise ComboCategoryRemediationError(
                f"expected 7 governed reviews for {model_sku}, found {len(model_reviews)}"
            )
        products[model_sku] = ReviewedComboProduct(
            model_sku=model_sku,
            product_name=str(row["product_name"]),
            source=str(row["source"]),
            retailer=str(row["retailer"]),
            product_url=str(row["product_url"]),
            specifications=dict(specifications),
            features=tuple(str(value) for value in row.get("features", [])),
            review_ids=model_reviews,
        )
    return ReviewedComboEvidence(products=products, review_rows=selected_reviews)


class ComboCategoryRemediationService:
    def inspect(
        self,
        cursor: Any,
        evidence: ReviewedComboEvidence,
        *,
        require_expected_category: bool = False,
    ) -> ComboCategoryPlan:
        conflicts: list[str] = []
        category_rows = cursor.execute(
            """
            SELECT category_id, category_name
            FROM dbo.product_categories
            WHERE category_name IN (?, ?) AND is_active = 1
            """,
            CURRENT_CATEGORY,
            EXPECTED_CATEGORY,
        ).fetchall()
        categories = {str(row[1]): int(row[0]) for row in category_rows}
        for name in (CURRENT_CATEGORY, EXPECTED_CATEGORY):
            if name not in categories:
                conflicts.append(f"governed category is missing or inactive: {name}")

        review_ids = tuple(sorted(evidence.review_rows))
        placeholders = ", ".join("?" for _ in review_ids)
        rows = cursor.execute(
            f"""
            SELECT
                JSON_VALUE(r.raw_metadata_json, '$.dataset_review_id'),
                r.review_id,
                ds.source_name,
                r.review_url,
                r.listing_id,
                pl.listing_url,
                rsm.product_sku_id,
                ps.model_number,
                ps.manufacturer_sku,
                ps.product_id,
                p.product_name,
                p.model_number,
                pc.category_name,
                pl.product_id,
                pls.product_id,
                pls.source_id,
                pl.source_id,
                pls.mapping_status
            FROM dbo.reviews AS r
            INNER JOIN dbo.data_sources AS ds ON ds.source_id = r.source_id
            INNER JOIN dbo.review_sku_mappings AS rsm
                ON rsm.review_id = r.review_id AND rsm.mapping_status = 'exact'
            INNER JOIN dbo.product_skus AS ps ON ps.product_sku_id = rsm.product_sku_id
            INNER JOIN dbo.products AS p ON p.product_id = ps.product_id
            INNER JOIN dbo.product_categories AS pc ON pc.category_id = p.category_id
            INNER JOIN dbo.product_listings AS pl ON pl.listing_id = r.listing_id
            LEFT JOIN dbo.product_listing_skus AS pls
                ON pls.listing_id = r.listing_id
               AND pls.product_sku_id = rsm.product_sku_id
            WHERE JSON_VALUE(r.raw_metadata_json, '$.evidence_origin') = ?
              AND JSON_VALUE(r.raw_metadata_json, '$.dataset_review_id') IN ({placeholders})
            ORDER BY JSON_VALUE(r.raw_metadata_json, '$.dataset_review_id'), r.review_id
            """,
            DATASET_ORIGIN,
            *review_ids,
        ).fetchall()

        by_review: dict[str, list[Any]] = {}
        for row in rows:
            by_review.setdefault(str(row[0] or ""), []).append(row)
        traces: list[ComboReviewTrace] = []
        product_models: dict[int, set[str]] = {}
        product_reviews: dict[int, set[str]] = {}
        product_skus: dict[int, set[int]] = {}
        product_identifiers: dict[int, set[str]] = {}
        product_rows: dict[int, Any] = {}

        for dataset_review_id in review_ids:
            matches = by_review.get(dataset_review_id, [])
            if len(matches) != 1:
                conflicts.append(
                    f"review {dataset_review_id} resolved to {len(matches)} database identities"
                )
                continue
            row = matches[0]
            expected_review = evidence.review_rows[dataset_review_id]
            expected_model = str(expected_review["model_sku"])
            expected_source = SOURCE_ALIASES.get(str(expected_review["source"]).casefold())
            if row[2] != expected_source:
                conflicts.append(
                    f"review {dataset_review_id} source conflict: {row[2]!r}"
                )
            if str(row[3] or "") != str(expected_review["source_url"]):
                conflicts.append(f"review {dataset_review_id} URL conflicts with reviewed evidence")
            expected_tokens = _identity_tokens(expected_model)
            actual_tokens = {
                token
                for token in (normalize_identifier(row[7]), normalize_identifier(row[8]))
                if token
            }
            if not expected_tokens.intersection(actual_tokens):
                conflicts.append(f"review {dataset_review_id} SKU conflicts with {expected_model}")
            if row[9] != row[13] or row[9] != row[14]:
                conflicts.append(
                    f"review {dataset_review_id} product/listing/SKU relationship conflicts"
                )
            if row[15] != row[16] or row[17] not in ("confirmed", "candidate"):
                conflicts.append(
                    f"review {dataset_review_id} listing/SKU governance relationship conflicts"
                )
            allowed_categories = {EXPECTED_CATEGORY} if require_expected_category else {
                CURRENT_CATEGORY,
                EXPECTED_CATEGORY,
            }
            if row[12] not in allowed_categories:
                conflicts.append(
                    f"review {dataset_review_id} has unapproved current category {row[12]!r}"
                )
            product_id = int(row[9])
            product_rows[product_id] = row
            product_models.setdefault(product_id, set()).add(expected_model)
            product_reviews.setdefault(product_id, set()).add(dataset_review_id)
            product_skus.setdefault(product_id, set()).add(int(row[6]))
            product_identifiers.setdefault(product_id, set()).update(actual_tokens)
            traces.append(
                ComboReviewTrace(
                    dataset_review_id=dataset_review_id,
                    database_review_id=int(row[1]),
                    source_name=str(row[2]),
                    review_url=str(row[3]) if row[3] is not None else None,
                    listing_id=int(row[4]),
                    listing_url=str(row[5]),
                    product_sku_id=int(row[6]),
                    sku_model_number=str(row[7]) if row[7] is not None else None,
                    manufacturer_sku=str(row[8]) if row[8] is not None else None,
                    product_id=product_id,
                    product_name=str(row[10]),
                    product_model_number=str(row[11]) if row[11] is not None else None,
                    current_category=str(row[12]),
                    expected_category=EXPECTED_CATEGORY,
                )
            )

        products: list[ComboProductPlan] = []
        seen_models: set[str] = set()
        for product_id, models in sorted(product_models.items()):
            if len(models) != 1:
                conflicts.append(f"product {product_id} resolves to governed models {sorted(models)}")
                continue
            model_sku = next(iter(models))
            if model_sku in seen_models:
                conflicts.append(f"governed model {model_sku} resolves to multiple products")
            seen_models.add(model_sku)
            row = product_rows[product_id]
            normalized_category, _ = classify_category(str(row[10]))
            if normalized_category != EXPECTED_CATEGORY:
                conflicts.append(
                    f"database product {product_id} name does not independently identify a combo alarm"
                )
            reviewed = evidence.products[model_sku]
            products.append(
                ComboProductPlan(
                    product_id=product_id,
                    product_name=str(row[10]),
                    product_model_number=str(row[11]) if row[11] is not None else None,
                    product_sku_ids=tuple(sorted(product_skus[product_id])),
                    sku_identifiers=tuple(sorted(product_identifiers[product_id])),
                    current_category=str(row[12]),
                    proposed_category=EXPECTED_CATEGORY,
                    supporting_review_ids=tuple(sorted(product_reviews[product_id])),
                    supporting_reviewed_evidence={
                        "panel_product_name": reviewed.product_name,
                        "panel_model_sku": reviewed.model_sku,
                        "panel_category": "Smoke + CO Alarm",
                        "panel_product_url": reviewed.product_url,
                        "specifications": reviewed.specifications,
                        "features": list(reviewed.features),
                    },
                )
            )

        if seen_models != set(TARGET_MODELS):
            conflicts.append(
                f"database target model population is {sorted(seen_models)}, expected {sorted(TARGET_MODELS)}"
            )
        if len(traces) != 14:
            conflicts.append(f"database trace contains {len(traces)} reviews, expected 14")
        return ComboCategoryPlan(
            products=tuple(products),
            reviews=tuple(traces),
            conflicts=tuple(sorted(set(conflicts))),
            expected_category_id=categories.get(EXPECTED_CATEGORY),
            current_category_id=categories.get(CURRENT_CATEGORY),
        )

    def remediate(self, cursor: Any, evidence: ReviewedComboEvidence) -> dict[str, Any]:
        before = self.inspect(cursor, evidence)
        if not before.valid or before.expected_category_id is None:
            raise ComboCategoryRemediationError(
                f"category remediation preflight conflicts: {before.conflicts}"
            )
        changed: list[int] = []
        for product in before.products:
            if product.current_category == EXPECTED_CATEGORY:
                continue
            if product.current_category != CURRENT_CATEGORY or before.current_category_id is None:
                raise ComboCategoryRemediationError(
                    f"product {product.product_id} category changed after preflight"
                )
            cursor.execute(
                """
                UPDATE dbo.products
                SET category_id = ?, updated_at = SYSUTCDATETIME()
                WHERE product_id = ? AND category_id = ?
                """,
                before.expected_category_id,
                product.product_id,
                before.current_category_id,
            )
            if cursor.rowcount != 1:
                raise ComboCategoryRemediationError(
                    f"product {product.product_id} changed concurrently; expected one update"
                )
            changed.append(product.product_id)

        after = self.inspect(cursor, evidence, require_expected_category=True)
        if not after.valid:
            raise ComboCategoryRemediationError(
                f"post-update category validation conflicts: {after.conflicts}"
            )
        before_relationships = _relationship_signature(before)
        after_relationships = _relationship_signature(after)
        if before_relationships != after_relationships:
            raise ComboCategoryRemediationError("review/listing/SKU relationships changed")
        return {
            **after.report(mode="write", writes_enabled=True),
            "updated_product_ids": sorted(changed),
            "reused_product_ids": sorted(
                product.product_id
                for product in before.products
                if product.current_category == EXPECTED_CATEGORY
            ),
            "unrelated_products_modified": 0,
            "relationship_changes": 0,
        }


def _identity_tokens(model_sku: str) -> set[str]:
    return {
        token
        for token in (normalize_identifier(value) for value in model_sku.split("/"))
        if token
    }


def _relationship_signature(plan: ComboCategoryPlan) -> tuple[tuple[Any, ...], ...]:
    return tuple(
        sorted(
            (
                row.dataset_review_id,
                row.database_review_id,
                row.listing_id,
                row.product_sku_id,
                row.product_id,
            )
            for row in plan.reviews
        )
    )
