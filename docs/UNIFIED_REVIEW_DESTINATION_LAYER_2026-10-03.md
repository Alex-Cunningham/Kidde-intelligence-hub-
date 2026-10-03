# Unified source-review and destination analytical layer

This additive local layer supports one reporting experience without claiming that native and network counts are additive unique customer reviews. Existing native/network bundles remain immutable.

Final private bundle: `data/raw/unified_v2_integration/full_v2_2026-10-03/`. The earlier full directory is superseded; v2 preserves the original native canonical_status field and adds canonical_identity_scope separately.

## Grain and trustworthy counts

`CanonicalReview.csv` / SQLite `canonical_review` contains 4,450 **native source-review candidates**. The table name does not establish a cross-source customer-review universe. Original Review IDs, full text, rating, moderation, product evidence and provenance are retained. Submission, published date, review_date, model and generation remain unknown/unapproved. `canonical_identity_scope` explicitly labels the source-only candidate status.

`ReviewDestination.csv` / SQLite `review_destination` contains 909 network destination observations. All canonical_review_key links are null, because none is approved. Destination-scoped Review ID and Product ID identity are preserved. The table retains its source CSV Review Submission Date and raw First Moderated timestamp separately; no native date alias is used.

**Canonical customer-review count is unknown (null), not 5,359.** The DAX canonical customer count is BLANK. Native source-review volume and network destination volume are separate measures. SourceProduct has 325 unique source-scoped keys (182 native,143 network), with no cross-source approved product/model join. UPC candidates and repeated-content groups remain disconnected evidence, not relationship dimensions.

The SQL model enforces unique native source Review ID, unique destination/Review ID pairs and nullable foreign keys. No physical appended review fact is created. Both left-join directions retain their respective source counts; no review multiplication occurs. Until canonical links are approved, the Power BI model deliberately has no active CanonicalReview→ReviewDestination relationship. Shared source-product keys filter each fact within its source namespace; separate NativeDate and NetworkDate tables preserve their different semantics.

## Cross-source investigation

All 4,450 native and 909 network records were inspected:

- Exact cross-source Review ID intersection: 0.
- Exact nonblank title+body+rating matches: 0.
- Normalized nonblank body+rating matches (Unicode normalization, HTML unescape, whitespace/case normalization):0.
- Network 909 destination records also have 909 distinct observed Review IDs. Four exact nonblank content groups and seven normalized content groups repeat; the latter cover 17 observations. Blank text is excluded from matching evidence. Shared generic/repeated text is not proof of a shared customer identity.
- Native/network Product ID string intersection: 0; their namespaces are not assumed equivalent.
- Exact source UPC-token intersection: 85. These yield 98 source product candidate pairs covering 92 network product keys; six network keys have multiple native candidates. Leading zeros and token lengths are preserved. No UPC/model approval or review deduplication follows from a shared token.
- Combining a candidate UPC product link, equal rating and equal displayed calendar date yields 0 weak review pairs. The compared date labels differ (native UI Posted versus network CSV Submission), so this check is not an equivalence contract even when values might match.

Absence of these matches does not prove distinct underlying originals. Bazaarvoice/source lineage or separately governed identity evidence is still required before resolving syndication or promoting network observations into canonical customer-review counts.

## Analytical dates, periods and coverage

Native trends use UI displayed Posted date, explicitly not verified submission. Network trends use the labeled CSV Submission Date with unknown timezone. Before/after September 1, 2024 is descriptive only. Both retain separate counts, ratings, star shares and source coverage; empty populations remain null. No global average or combined customer-review total is supplied.

The parent's new source observations (all-time native 8,920 and Connections 56,846 filtered review records) are acquisition metadata, not this analytical population or canonical counts. The pre-2024 archive is excluded from the primary Jan 2024-onward model. Network historical coverage is partial. Amazon row-level evidence remains unavailable. August client 991 remains unreconciled; source publication-filter counts, submission-calendar counts and native UI Posted counts must not be mixed into a coverage percentage without compatible scope and date semantics.

## Files and validation

Engineering: `src/processing/bazaarvoice_staging/unified_review_evidence.py`, `scripts/build_unified_review_evidence.py`, `scripts/qa_unified_review_evidence.py`, `tests/test_unified_review_evidence.py`.

Private outputs include CanonicalReview, ReviewDestination, SourceProduct, separate dates and monthly trends, Coverage, candidate links, disconnected repeated-content/UPC evidence, local SQLite, Measures.dax and semantic_model.json. Raw text/IDs remain local and ignored by Git. Safe receipts: `exports/unified_v2_integration_2026-10-03.json`, `exports/unified_v2_reconciliation_2026-10-03.json`, and `exports/unified_v2_acceptance_2026-10-03.json`.

The converter validates input bundle hashes and catalog provenance, rechecks 909 network raw row/file/stage bindings, and preserves every source CSV field. Fourteen real-data acceptance checks prove source roundtrip, grain, product foreign keys, unknown native submission, no approved bridge/model values, unknown canonical total and nonmultiplying SQL joins. Six regression tests cover matching IDs/content that must not merge, repeated destination content, empty text, unsupported native dates/models, duplicate source IDs and destination pairs, UPC token preservation, and bundle tampering. Final complete suite results and exact hashes are recorded in the acceptance receipt.

No production/cloud writes or coordination edits were performed by this engineering worker. Power BI project consolidation/rendering and current Azure read-only preflight are separate parent-owned workstreams. Passing local tests does not establish Power BI runtime rendering or permission to deploy.

Complete workspace regression: **523 tests passed in 4.572 seconds**. The existing weekly-test output artifact was restored byte-for-byte.
