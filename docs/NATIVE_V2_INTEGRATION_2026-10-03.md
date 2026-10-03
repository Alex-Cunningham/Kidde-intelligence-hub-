# Native V2 integration and deployment gate — 2026-10-03

The sealed native UI population now runs through source-faithful canonical candidates into local V2 explorer/performance views and importable Power BI tables. All 4,450 identities and full review texts are retained, with no join multiplication. This is an executable integration, not a production promotion.

## Local system

`src/processing/bazaarvoice_staging/v2_integration.py` and `scripts/build_native_v2_integration.py` consume verified base/product seals. Local immutable output is `data/raw/native_v2_integration/full_v3_2026-10-03/`:

- `ReviewExplorer.csv`: 4,450 candidates with stable SHA256 source/destination/review keys, full text, rating, source product, moderation, independent dates and raw hash/card lineage.
- `SourceProduct.csv`: 182 exact source product identities. Descriptive source brand/category only; approved model and generation remain null.
- `Date.csv`: January 1, 2024–October 3, 2026. Relate date to **ui_displayed_posted_date**, never an inferred submission field.
- `MonthlyTrend.csv`: 34 points, unobserved periods null.
- `SourceCoverage.csv`: native included; network/Amazon/other sources explicitly absent from this model, with unknown volume null.
- `v2_native.sqlite`: `canonical_review_candidates`, `vw_v2_review_explorer`, `vw_v2_review_performance`, and explicitly named `vw_v2_ui_posted_review_trend`.
- `semantic_model.json` and `Measures.dax`: one-to-many, single-direction relationships; distinct governed review volume; rating-first measures; six report page roles and review-key drillthrough.

Raw CSV, SQLite and row-level model files remain private local artifacts and must not be committed. The aggregate-only package receipt is `exports/native_v2_integration_2026-10-03.json`.

The existing `CollectedReview` ingestion requires model_sku, product_name and brand and resolves product identity from those tokens. The source adapter does not invent those values or feed observed Product IDs into approved model matching. It instead materializes candidates with the V2 rating fields and validates them against the existing `ReviewPerformanceRow`/`summarize_reviews` oracle. `review_date`, submission, publication, model and generation stay null. Explicit UI Posted date is a separate analytical field. No native CSV/UI merge is performed.

## Reconciliation

Every layer contains 4,450 distinct candidates: sealed source → canonical candidates → explorer → performance → Power BI fact. Rating sum 12,100; mean 2.719101123595505617977528090. Source products 182. Production canonical promotions: zero. Submission-date and model-mapping quarantines: 4,450 each.

`exports/native_v2_hostile_reconciliation_2026-10-03.json` checks displayed-date periods: 2024 2,043; January–August 2024 1,355; September 2024 onward 3,095; August 2026 19. The latter is not an August submission benchmark. Empty population metrics are null; one-review mean equals its source rating. Star partitions sum to 4,450, and no row is assigned an approved model. Date comparisons are descriptive, not causal.

Complete final regression suite: 510 tests passed in 4.290 seconds. Six integration tests passed. Exact code and bundle hashes are recorded in `exports/native_v2_acceptance_2026-10-03.json`. Integration tests exercise identity collision/conflict rejection, full-text CSV round-trip, invalid rating rejection, exact local SQL/oracle reconciliation, null canonical fields, immutable output, and deployment packet hash tamper rejection. The preexisting fixed-output weekly test artifact was restored byte-for-byte after testing.

## Azure preparation, not execution

`sql/011_v2_product_identity_foundation.sql` and `sql/012_v2_rating_first_serving.sql` remain unchanged. Their exact hashes are bound in `exports/native_v2_deployment_preflight_2026-10-03.json`. Existing disposable validation evidence is separate from current production validation. The integration worker made no Azure connection, schema modification, review insert, or firewall change; the parent attempted read-only portal checks that were blocked.

1. Run `sql/native_v2_deployment_preflight.sql` SELECT-only against the human-approved target. Record database, canonical baseline count, duplicate source identities, prerequisite objects, and existing V2 view definitions.
2. Validate and separately approve 011/012 on the actual target. Preserve prior view definitions for rollback. 011 identity foundations stay unpopulated until governed approvals; do not approve 182 catalog IDs as V2 models merely because their source joins match.
3. `scripts/deploy_native_v2_candidates.py --bundle <local bundle>` performs offline hash/count preparation only. Its optional apply path requires `ALLOW_AZURE_SQL_WRITES=true` and an external human approval JSON binding action `stage_native_v2_candidates`, exact batch SHA, migration hashes, server, database, approved=true and approved_by. The script never creates that approval.
4. Approved execution requires existing 011/012 objects, creates isolated candidate tables using `sql/native_v2_candidate_staging.sql`, then inserts exactly 4,450 quarantined candidates in a transaction. It checks unique identity, count, rating sum 12,100, zero submitted dates and zero model IDs before commit. Existing batch replay fails closed. It does not modify dbo.reviews, canonical product mappings, or existing serving views.
5. Run SELECT-only `sql/native_v2_deployment_postflight.sql` with the approved batch. Canonical dbo.reviews must equal its preflight count. Any failed in-transaction check rolls back. Later logical withdrawal is separately authorized through `sql/native_v2_candidate_withdrawal.sql`; evidence remains auditable. Existing 011/012 objects are not dropped.

Expected impact: two isolated candidate tables, one batch and 4,450 candidate rows, no canonical review changes, no approved mappings. Storage includes full text and lineage payload; measure actual SQL storage and query latency in approved validation before production. Promotion into dbo.reviews and client submission-date trends is blocked by unresolved date meaning/source governance, in addition to human production authorization. Those are separate gates, not approval implied by a passing local test.


## Migration release execution and current blockers

`scripts/deploy_v2_identity_serving_migrations.py` prepares the exact ordered 011→012 release packet offline by default (`exports/native_v2_migration_release_2026-10-03.json`). Its separate apply path requires a human approval bound to action `deploy_v2_migrations_011_012`, exact migration SHA list, server/database, approved=true and approved_by, plus the repository write setting. A new private receipt path is required. Prior V2 definitions and baseline review, taxonomy and identity-table counts are saved before execution. Each migration owns its SQL transaction, so this runner uses autocommit true rather than nesting a Python transaction around SQL transactions. It verifies canonical, taxonomy and identity population remain unchanged, and checks generated objects and key serving-column types. Candidate staging uses a different approval and a single connection-managed transaction.

Both migrations are rerun-guarded (011 IF OBJECT_ID and 012 CREATE OR ALTER). A SQL failure rolls back that migration; a previously committed 011 remains an empty/additive foundation if 012 fails. Inspect the private step receipt, repair only under renewed approval, and rerun the exact approved migration. If existing 012 definitions must be restored, use the saved `prior_views` definitions in a separately approved transaction. Do not drop 011 tables or reverse any populated identity tables. A postflight discrepancy after a committed migration requires investigation and separately approved recovery, not an automatic destructive rollback.

No live execution or disposable atomicity test was performed for the new release scripts. Current production SELECT checks were blocked by firewall access on October 3; prior October 2 validation is historical evidence only. Network access authorization and successful live read-only preflight are prerequisites in addition to migration approval. Power BI upload was separately blocked pending explicit approval for review-level data to the signed-in cloud destination. Local tables and local semantic-model work remain available.

The first bundle is retained unchanged; `full_v3_2026-10-03` corrects all four DAX numerator predicates with KEEPFILTERS so rating slicers intersect rather than overwrite the numerator context. Individual-rating regression cases verify percentage behavior. DAX has not been executed in the Power BI engine; local oracle/filter tests are not represented as runtime report validation.


The v3 bundle additionally wraps all star-count numerators in COALESCE(...,0), yielding zero percent for an absent star category when the selected denominator is positive. DIVIDE keeps the empty-denominator result blank. Earlier bundles remain unchanged.

Migration receipts persist execution_started before SQL, execution_completed/postflight_pending immediately after result draining, then postflight_passed or postflight_error. Completed SQL remains marked applied and production_write_executed=true even if validation fails afterward. Execution or result-retrieval errors leave an explicit uncertain outcome requiring target reconciliation; no rollback is inferred. Receipt errors contain exception type and fixed safe diagnostic text, not raw connection details. Mock failure tests verify both cases. These receipt tests do not claim live SQL transaction validation.
