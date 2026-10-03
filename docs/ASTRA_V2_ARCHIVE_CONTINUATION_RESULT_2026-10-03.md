# Kidde V2 — full native archive and unified build result

The native archive requested on October 3, 2026 is captured and verified. The primary client cohort remains separate and unchanged. Azure SELECT-only preflight now passes, and one consolidated six-page Power BI project is saved locally. Actual Power BI rendering, source-governance decisions, and production release remain outstanding.

| Population | Verified result |
|---|---:|
| Connections displayed reviews, current snapshot | 56,846 |
| Connections questions / combined content | 7,624 / 64,470 |
| Connections retailers | 8 |
| Native reviews exposed and captured across all dates | 8,920 distinct native Review IDs |
| Primary: January 1, 2024 through October 3, 2026 submission-filter cohort | 4,450, 178 pages |
| Archive: earliest available through December 31, 2023 submission-filter cohort | 4,470, 179 pages |
| Primary/archive ID intersection | 0 |
| Network records obtained from completed exports | 909 distinct destination observations |
| Network destination instances represented | 5 |
| Proven all-source canonical customer-review count | Unknown |

The approximately 56,884 reference is not the count displayed during this check; the current count is 38 lower. Connections explicitly labels its population as shopper-network reviews across eight retailers. Its review-only filter shows 56,846 of 64,470 combined questions and reviews. The native Manage Content view independently exposes 8,920 reviews. Neither the dashboard count nor a lack of matching ID strings proves the number of original canonical reviews.

The arithmetic difference between Connections and the 909 captured network observations is 55,937. Record-level membership, date/inclusion scope, and syndication are unresolved, so that difference is not a verified missing-review count. Subtracting native 8,920 gives 47,926, but those populations are also not interchangeable. No 56,884, 56,846, 9,829, or 5,359 unique-customer claim is made.

## Archive evidence and scope

The visible submission-date filter returned zero reviews for January 1, 2000–January 8, 2011, one through January 9, and one for January 9 alone. The earliest available submission-filter calendar day is therefore January 9, 2011 within the tested scope. The complete count partition matches the unfiltered native total. Individual submission timestamps and timezone remain unavailable; displayed Posted dates are not silently substituted. First Moderated Date also remains null because only Last moderated and history events were exposed.

The archive preserves all 4,470 Review IDs, ratings, titles, full visible text, source Product IDs and product fields, raw page/product evidence, collection timestamps, page/ordinal provenance, and SHA-256 seals. Every captured page is an immutable bounded checkpoint, with no overwrites or duplicate identities. A return-to-page pilot reproduced the oldest page's IDs exactly. Capture is a traversal over time, not an atomic server snapshot.

All 4,470 product dialogs bind directly to their source Review IDs. The 214 distinct Product IDs all join exactly to the retained 567-row source catalog. No product-name guess or UPC candidate became an approved V2 model. Archive moderation is 4,163 Approved and 307 Rejected; source catalog activity is 4,356 Active and 114 Inactive. This is all recorded moderation states, not a published-review-only population.

Private immutable archive paths:

- `data/raw/bazaarvoice_native_ui_archive/pre2024_full_2026-10-03`
- `data/raw/bazaarvoice_ui_products_archive/pre2024_full_2026-10-03`

History manifest SHA-256: `1a7e2ca0f72e10d7c95901ee71c686bc1fbade2e0593efe46fb3d5e385156e4e`.
Product manifest SHA-256: `232cc611ddcb6d56471eaa233c699c81f3f414272f635d1cd20df32a5d9eaadf`.

The archive is excluded from the primary model and report. The existing primary source and enrichment seals were verified unchanged. Future expansion can select an explicit archive scope, with date limitations still visible.

## Unified primary analytical layer

`data/raw/unified_v2_integration/full_v2_2026-10-03` contains a 4,450-row native `canonical_review` candidate table and a separate 909-row `review_destination` table. The destination-to-canonical link remains null for all 909 observations because no link is approved. Every input field was checked row by row; ratings sum to 12,100 and 3,640 respectively. Product keys remain source-scoped across 325 source-product keys.

Exact native/network ID, title/body/rating, and normalized body/rating checks yielded no cross-source matches in the primary corpus. Seven network repeated-content groups cover 17 observations and remain unresolved. Eighty-five shared UPC tokens yield 98 candidate product links, not approved identity links. There is no combined unique-review KPI.

## Azure and production preparation

Current authenticated production SELECT-only checks passed against `kidde-intelligence-sql / Kidde-Intelligence` after one serverless availability retry. The database has 765 existing reviews with 765 IDs, 56 tables, 24 views, and 826 table columns. All 80 expected object names and all table column/type/nullability/identity contracts match the October 2 baseline. Index, foreign-key and check-constraint counts remain 202, 149 and 212; their full definitions were not re-compared. All 24 current view definitions were downloaded and hash-preserved for recovery preparation.

Migration 011's 12 planned table names and 12 index names have no collisions; all seven existing FK dependencies are present. Migration 012's eight view names have no collisions; all nine existing dependencies are present, and 011 must precede 012. Isolated candidate staging tables are absent as expected. Production source/Review ID duplicate groups are zero. No migration, population, firewall change, or other SQL write was performed.

Migration execution is conditionally prepared, not approved. Exact-hash authorization, index/storage/locking release review, separate candidate ingestion approval, and source date/model governance remain required. The existing deployment packet is native-candidate-specific; the local network bridge does not inherit production write authorization. Recovery/postflight SQL and execution receipts are prepared but unexecuted.

## Power BI and Monday readiness

The consolidated project is `powerbi/KiddeV2UnifiedLocal/KiddeV2UnifiedLocal.pbip` with these six pages:

1. Review Performance: native rating/volume/retailer KPIs, six-metric monthly trend, and Brand/Retailer/Class comparison; Models Represented explicitly unavailable pending approved mappings.
2. Product Comparison: separate native comparison and network destination sections.
3. Product Explorer: source products with native volume/rating and separate network volume/average rating.
4. Customer Voice: source review text and rating distribution.
5. Review Explorer: actual source Review IDs, text, provenance, and separate network date/rating controls.
6. Insights & Opportunities: native pre/post September 1, 2024 volume, average rating, 1–2-star and 4–5-star shares, plus coverage limitations.

There are 70 visuals. All 82 Microsoft JSON schema files pass; five focused report tests pass; static rectangle checks found zero overlap or out-of-bounds elements. Seven drillthrough field candidates are configured, with exact source-field requirements. Compound drillthrough, filters, Power Query refresh, DAX runtime, and visual rendering remain unverified in actual Power BI. No screenshot/PDF from Power BI is claimed. Windows Power BI Desktop/VM/runtime was unavailable on this Mac; no external mockup was substituted.

Native trends use the labeled UI Posted date; network evidence uses CSV Review Submission Date. The date scopes are separate. Network history is partial July–September 2026, so no pre-2024 network trend or causal TruePoint claim is invented.

**Monday client-ready status: NO-GO.** A defensible readiness percentage is not available without an agreed acceptance denominator; it is not reported as 100% merely because code and schema checks pass. The next concrete step is actual refresh/render/filter/drillthrough QA of this local project in an authorized Windows Power BI environment, or the already identified, explicitly approved cloud data-transfer route. Source governance and coverage reconciliation must also be resolved before client release.

Compatible August coverage percentage remains unestablished. The 991 benchmark uses unresolved date/inclusion scope and inconsistent star/product subtotals. Network August content-publish extracts contain 516 observations; their CSV-submission-date August count is 513. Neither may be divided by 991 as verified comparable coverage. Amazon's 482 aggregate provenance is retained, but Amazon review rows, ASIN/marketplace scope, and rights/source workflow are still missing. Product generation, competitive comparisons, and the RGCUDR-RW versus RGUCDR-RW conflict remain unapproved.

## Validation and approval boundaries

The full workspace suite passed 533 tests. Independent checks verified every one of the 4,470 archive product bindings, all page hashes and ID order, the primary/archive partition, and both immutable seals. The unified primary bundle passed 18 independent checks and exact all-field roundtrip validation. Raw review data stays local and out of Git.

Automatic approval review previously rejected uploading the 4,450-record review-level CSV (including text and IDs) to `acunningham@truepointagency.com` TruePoint OneDrive through Power BI because that exact transfer lacked destination-specific approval. The new request expressly preserved this gate. No alternate cloud path or paste was used. New Bazaarvoice report emails to `kiddeteam@truepointagency.com`, production migrations/ingestion, publication, and existing client-report replacement remain separately gated.

Safe receipts: `exports/bazaarvoice_archive_acceptance_2026-10-03.json`, `exports/bazaarvoice_archive_independent_qa_2026-10-03.json`, `exports/bazaarvoice_connections_population_2026-10-03.json`, `exports/azure_read_only_retry_2026-10-03.json`, `exports/unified_v2_independent_qa_2026-10-03.json`, and `exports/powerbi_unified_acceptance_2026-10-03.json`.
