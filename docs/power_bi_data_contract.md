# Power BI Data Contract — Backend V1

This serving layer is a read-only contract over governed Azure SQL evidence. It does not
change source facts, calculate strategy, or replace evidence lineage. All timestamps ending
in `_utc` are stored UTC values.

## Evidence layers

- **Observed facts:** products, SKUs, listings, source prices, source aggregate ratings,
  retailer aggregate review counts, captured review text, and source-observed review ratings.
- **Calculated evidence:** review ratings explicitly labeled `calculated` and rows in
  `calculated_metrics`. Calculated review ratings must not be relabeled as source-observed.
- **AI/rule-derived interpretation:** deterministic sentiment, theme assignments, and
  intelligence signals. These remain separate from observed source facts.
- `current_retailer_aggregate_review_count` is a retailer observation. It is not the number
  of individual reviews captured in `vw_review_evidence`.

## Views

### `dbo.vw_product_sku_master`

- **Role:** SKU dimension.
- **Grain:** exactly one row per canonical SKU.
- **Stable key:** `product_sku_id` (`sku_id` is a client-readable alias of the same key).
- **Filters:** brand, category, confirmed family, lifecycle, active/current flags.
- **Measures:** normally none; SKU row count is safe as a distinct count.
- **Family rule:** selects one confirmed family deterministically, preferring confirmed
  primary membership. Candidate and rejected families are excluded.

### `dbo.vw_product_listing_current`

- **Role:** current retailer-listing fact.
- **Grain:** exactly one row per source listing.
- **Stable key:** `listing_id`.
- **Foreign keys:** `product_id`; nullable `product_sku_id` when no confirmed SKU mapping exists.
- **Filters:** source/retailer, brand, category, availability, currency.
- **Measures:** current price, aggregate rating, retailer aggregate review count.
- **Latest rule:** price uses `(observed_at DESC, price_observation_id DESC)`; rating/review
  count uses `(observed_at DESC, rating_review_observation_id DESC)`. Power BI must not add
  another “latest” calculation.
- A listing with multiple mappings exposes only the deterministic confirmed mapping,
  preferring primary and then mapping confidence. Unconfirmed mappings remain null here.

### `dbo.vw_review_evidence`

- **Role:** captured-review fact.
- **Grain:** exactly one row per governed captured review with an exact SKU mapping.
- **Stable key:** `review_id`; `dataset_review_id` is the stable dataset-local evidence key.
- **Foreign keys:** `product_sku_id`, `product_id`, `listing_id`, `source_id`.
- **Filters:** dataset origin, pair, source, brand, category, date, rating evidence type,
  incentivized/verified status, deterministic sentiment.
- **Measures:** captured review distinct count, captured rating measures split by
  `rating_evidence_type`, sentiment counts.
- Themes are concatenated for display only. Use `vw_review_theme_facts` for theme measures.

### `dbo.vw_review_theme_facts`

- **Role:** review/theme bridge fact.
- **Grain:** one row per current review × theme assignment.
- **Stable key:** `review_term_assignment_id`.
- **Foreign keys:** `review_id`, `product_sku_id`, `taxonomy_term_id`, `review_analysis_id`.
- **Filters:** theme, role, theme sentiment, source, brand, category, analysis version.
- **Measures:** assignment count and distinct review count. Use distinct review count when
  answering “reviews mentioning theme.”

### `dbo.vw_intelligence_signals`

- **Role:** governed intelligence-signal fact.
- **Grain:** exactly one row per intelligence signal.
- **Stable keys:** `intelligence_signal_id` and deterministic `signal_key`.
- **Foreign keys:** resolved nullable brand/category/SKU/product keys plus pair identity.
- **Filters:** signal type, scope, evidence status, workflow status, severity, analysis version.
- **Measures:** sample size, governed evidence count, review/metric evidence-link counts.
- Descriptions are persisted factual signal descriptions. The view does not create strategic
  recommendations or portfolio claims.

### `dbo.vw_intelligence_signal_evidence_facts`

- **Role:** typed signal/evidence lineage bridge.
- **Grain:** one row per generic signal-evidence link.
- **Stable key:** `intelligence_signal_evidence_id`; `evidence_key` is a readable typed key.
- **Foreign keys:** `intelligence_signal_id` plus exactly one typed evidence ID.
- Use this view for signal-to-review and signal-to-calculated-metric drill-through. Do not
  create a direct many-to-many signal/review relationship.

### `dbo.vw_competitive_product_pairs`

- **Role:** matched-pair comparison fact.
- **Grain:** exactly one row per governed matched pair containing one Kidde SKU and one
  First Alert SKU.
- **Stable key:** `pair_identity`.
- **Foreign keys:** Kidde and First Alert SKU/product/listing IDs.
- **Filters:** category, pair, evidence status, analysis version.
- **Measures:** side-specific price/rating/aggregate-review facts and guarded differences.
- Pair membership comes from the governed review provenance `panel_pair_id` and exact SKU
  mapping. It is not inferred from product names.
- Price difference is null unless both prices exist in the same currency. Rating difference
  is null unless both aggregate ratings exist. Missing observations remain null.

## Recommended Power BI relationships

Use single-direction, one-to-many relationships unless noted:

1. `vw_product_sku_master[product_sku_id]` →
   `vw_product_listing_current[product_sku_id]` (nullable on listing side).
2. `vw_product_sku_master[product_sku_id]` →
   `vw_review_evidence[product_sku_id]`.
3. `vw_review_evidence[review_id]` → `vw_review_theme_facts[review_id]`.
4. `vw_product_sku_master[product_sku_id]` →
   `vw_intelligence_signals[product_sku_id]` for SKU-scoped signals only.
5. `vw_intelligence_signals[intelligence_signal_id]` →
   `vw_intelligence_signal_evidence_facts[intelligence_signal_id]`.
6. For review drill-through, relate `vw_review_evidence[review_id]` →
   `vw_intelligence_signal_evidence_facts[review_id]`, filtered to `evidence_type = review`.
7. Keep `vw_competitive_product_pairs` as a comparison fact. If relating both side-specific
   SKU keys to one SKU dimension creates ambiguity, use two role-playing copies of the SKU
   dimension (`Kidde SKU` and `First Alert SKU`) or leave one relationship inactive.

Avoid bidirectional filtering and avoid joining review themes directly to signals.

## Example business questions

- **SKU master:** Which current Kidde SKUs exist by category, family, and lifecycle?
- **Current listings:** What is the latest observed retailer price, aggregate rating, review
  count, and availability for each listing?
- **Review evidence:** What captured-review sentiment and rating-evidence mix is visible by
  SKU, source, category, and review date?
- **Theme facts:** Which governed themes recur in distinct captured reviews, and where?
- **Signals:** Which evidence-backed signals are directional, reviewed, or awaiting review?
- **Signal evidence:** Which reviews or calculated metrics support a selected signal?
- **Competitive pairs:** How do the governed Kidde/First Alert pairs compare on available
  retailer observations and comparable product attributes?

## Known limitations

- The review panel contains 58 governed captured reviews and is directional, not portfolio-wide.
- Retailer aggregate counts and captured-review counts have different grains and must remain separate.
- Nineteen review ratings are calculated/reconstructed evidence and remain labeled `calculated`.
- Current-listing observations can be null when no governed price/rating observation exists.
- Retailer/source differences can confound pair comparisons.
- Only confirmed family and listing/SKU relationships appear in dimensional columns.
- Pair evidence status is null where no governed pair-level signal persisted an explicit status.
- Confidence is null where the persisted signal has evidence status but no numeric confidence.
- Product attributes reflect the latest governed sourced specification per product/field; missing
  or differently normalized specifications remain null rather than being inferred.
