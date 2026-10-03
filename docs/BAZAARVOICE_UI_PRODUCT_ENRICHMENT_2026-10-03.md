# Native UI product enrichment — 2026-10-03

Additive, local-only enrichment of the immutable native UI review corpus. Actual Product IDs come from each review's visible product dialog. No product-name join, CSV corpus merge, production write, approved V2 model/SKU mapping, or client completeness claim is made.

## Verified result

- 178 product pages, 4,450 exact ordered review bindings, 182 distinct visible Product IDs; zero missing/conflicting product evidence in this run.
- All 4,450 IDs bind exactly to one row in the retained 567-product catalog. Observed catalog activity: 3,999 review bindings Active, 451 Inactive; activity is descriptive source metadata.
- All recorded statuses: Approved 4,270; Rejected 179; Pending 1. Status is parsed from the anchored moderation footer, never arbitrary body words. Last moderated is preserved separately.
- All-status mean: 2.719101123595505617977528090. Stars 1–5: 2,309 / 159 / 106 / 225 / 1,651. One-star share 51.8876404494%; 1–2 stars 55.4606741573%; 4–5 stars 42.1573033708%; five stars 37.1011235955%.
- 34 monthly displayed-Posted-date points, January 2024 through October 3, 2026. Unobserved periods retain null metrics. Arbitrary period comparisons and the September 1, 2024 boundary are descriptive only, with no causal interpretation.
- Product capture UTC: 2026-10-03T06:04:56.447Z through 2026-10-03T06:30:02.348Z.
- 134 product sidecars persist matching visible pagination. Another 44 preserve no second pagination label; this is explicitly recorded as `not_recorded_original_page_hash_bound`. All 178 bind to original page SHA, exact source URL/page, requested range, and ordered review identity/card ordinal. Original review-page pagination remains sealed. Missing labels were not synthesized.

## Date and coverage limits

The source advertises filtering by submission date, but the card's displayed Posted date is not proven equivalent to submission/published date or a known timezone. All 4,450 submission-date interpretations remain quarantined; submitted/published fields remain null. Queries with dates explicitly require `ui_displayed_posted_date`. Source moderation filters are supported; the default all-status population is not the published review population or a client benchmark.

Actual source product/brand/category filters are supported. Exact catalog labels are descriptive, not approved V2 taxonomy. Model/generation filters are rejected. All dialogs in the observed 4,450-review UI population were captured; this does not prove complete client history.

## Artifacts and lineage

Private local run: `data/raw/bazaarvoice_ui_products/full_2026-10-03/`. Raw product sidecars and review text stay local and must not be committed.

- Base UI manifest SHA256: `f224cc28e9ce1f30cd5c49f4cb6f9786671e19420b706e90582b19c887fc1334`.
- Product manifest SHA256: `49ed5df0c8f962df8435a6413a3ccdb3695c980f7278200bfba47613e2a2ee03`.
- Retained 567-product catalog SHA256: `2762e963b036941b4ab00cb9a6c792b815c420b44349c6208c4a8ed524fd2bf8`.
- Safe report: `exports/bazaarvoice_ui_products_full_2026-10-03.json`, SHA256 `5afa3a859f2850900752457bb0b354a372cc07918548d2e1739540fa8f174e09`.
- Safe byte-identical manifest copy: `exports/bazaarvoice_ui_products_manifest_2026-10-03.json`.

The adapter verifies the original UI seal, product/copy hashes, catalog hash, and enrichment seal before serving. One enrichment row per original Review ID prevents join multiplication. Local drillthrough returns the source review, bound product observation, original page/card evidence, and hashes. The final report verifies every one of the 4,450 captured raw product drillthroughs in one indexed pass. Safe exports contain aggregate product/status metrics and hashes, not review IDs, text, or per-review exception timestamps.

## Executable layer and validation

`src/processing/bazaarvoice_staging/ui_products.py` provides `query_products`, `monthly_products`, `compare_periods`, `drillthrough_product`, and verification. `scripts/stage_bazaarvoice_ui_products.py` seals a new immutable run and produces aggregate-only local results. Existing sealed runs are never rewritten.

44 focused Bazaarvoice tests pass. Product tests cover wrong identity/page/hash/ordinal/pagination, explicit missing-pagination metadata, source ID and catalog ambiguity, missing/conflicting source products without review loss, anchored moderation status, altered seals, immutable attempts, rating arithmetic/shares, null monthly gaps, arbitrary boundary periods, and unsupported filter/date semantics. Seven real-run acceptance checks pass, including one-row grain, rating/status/monthly totals, no approved model join, no inferred submission date, and all captured raw drillthrough bindings.
