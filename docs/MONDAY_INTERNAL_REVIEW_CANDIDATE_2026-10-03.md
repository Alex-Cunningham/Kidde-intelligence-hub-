# Monday internal-review candidate — local work complete, runtime gate open

The existing unified project was improved without restarting architecture or native acquisition. It now has six pages and 72 visual definitions, with a per-visual inventory. The source headline remains 4,450 distinct native source reviews from the Jan 2024–present submission-filter cohort; 4,470 archive reviews and 909 network destination observations remain separate. No source mapping, canonical promotion, cloud upload, publication or production write was performed.

| Requested result | Verified outcome |
|---|---|
| 1. Power BI opened/rendered | **NO**. Current host is macOS arm64; no Desktop/Windows VM/remote app is available. Existing browser flow requires the unapproved OneDrive transfer. |
| 2. Pages visually QA’d | **0 of 6 rendered pages**. All six page definitions and 72 visual definitions reviewed offline. |
| 3. Defects found/fixed | Missing network destination measure; ambiguous native retailer KPI; absent retailer rating comparison; archive/Amazon/Walmart/Connections coverage disclosure; Model versus source Product ID terminology; percentage denominator; submission-filter cohort versus Posted-date wording; defensive UTF-8 header handling. Clipping/blank visuals remain untested. |
| 4. Jan 2024–present review count | **4,450 distinct native source candidates**. Includes 4,270 Approved, 179 Rejected, one Pending. No all-source canonical total established. |
| 5. Native/network overlap | Exact Review ID intersection **0** against all 8,920 native IDs. No exact normalized title/body/rating match. Zero identifier intersection does not prove unrelated original reviews. |
| 6. Canonical network-only count | **0 additional canonical reviews proven; true unique count unknown**. All 909 are candidates only. |
| 7. Network observations | **909**, each with a distinct destination/Review ID key; no same-ID cross-destination case observed. All remain unresolved original identities. |
| 8. Compatible August coverage | **Not established**. No defensible percentage or compatible covered total. 386 is only numerical agreement across three benchmark cells, not validated coverage. |
| 9. Rating/trend reconciliation | Native sum 12,100 / 4,450 = **2.7191**. All 33 observed monthly buckets reconcile; no false zero for unobserved October. DAX runtime remains unverified. |
| 10. Drillthrough | Candidate field definitions checked; actual routes and filter context **unverified**. |
| 11. TruePoint comparison | Four metrics reconcile offline for Jan–Aug 2024 versus Sep 2024–present using UI Posted as an explicit proxy. Descriptive only, no causation. Interaction unverified. |
| 12. Coverage disclosure | Added to report definitions: native scope, excluded archive, separate partial network, Amazon unavailable, excluded Walmart slice, other history unverified, Connections not ingested volume. |
| 13. QA PDF | **None**. No actual Power BI export exists; no substitute render is claimed. |
| 14. Azure package | Exact unexecuted package at `exports/v2_production_package_2026-10-03_v2/`, status **HUMAN_REQUIRED**. |
| 15. Production authorization | Required separately for migrations and exact-batch candidate staging; both templates remain false. |
| 16. Remaining blockers | Windows render/refresh/interaction/PDF environment, source date and identity governance, network original identity, compatible benchmark definition, approved model mappings. Amazon may remain an explicit internal-review limitation. |
| 17. Internal-review percentage | **42.86% gate-evidence completion: 6/14 offline-supported, 8 runtime-unverified. NOT a readiness probability or release approval. Internal-review gate remains NO-GO.** |
| 18. Exact next action | In an authorized Windows Power BI Desktop environment, open the PBIP, point CSVRoot to the validated local bundle, refresh, inspect all 72 visuals and test all user journeys, then export and inspect a local QA PDF. |

## Verified comparison and identity findings

| Native UI Posted period | Volume | Average | 1–2 star share | 4–5 star share |
|---|---:|---:|---:|---:|
| Jan 1–Aug 31, 2024 | 1,355 | 3.1070 | 45.61% | 52.62% |
| Sep 1, 2024–present | 3,095 | 2.5493 | 59.77% | 37.58% |

The source cohort is selected by submission filter, but individual submission timestamps remain unknown. Posted-date metrics cannot be relabeled as submission-date metrics. Models and generations remain unavailable pending approval; source Product IDs are not promoted into Models or SKUs.

Network repeated content: nine rows in four groups have identical normalized title/body/rating and submission date, with different Review IDs and product IDs. They were not merged. Four native/network body-only hints are generic two-word phrases with different titles and years. Product ID strings overlap in two cases affecting 17 network rows, but cross-source namespaces are unproven; approved product joins remain zero.

August content-publish-window network counts are Home Depot US 358, Walmart 115, Home Depot Canada 9, Canadian Tire 34 (516 total). August CSV-submission-date counts are 353, 114, 9, 37 (513 total). Native August Posted count is 19. The benchmark is 991, including Amazon 482 with no row-level source, Costco US 4 and Canada 10 with missing rows. Matching 358, 9 and 19 gives a numerical agreement of 386 only. Walmart differs; Canadian Tire is outside the roster; benchmark eligibility/date rules are not proven. No combined coverage ratio is reported.

## Exact deployment and recovery boundary

Migration 011 proposes 12 tables and 12 explicit indexes; 012 proposes eight views. No existing collisions were observed in the passed SELECT preflight. A separately approved candidate step creates two tables, one quarantined batch and 4,450 candidate rows. Expected new approved canonical reviews: **0**; existing production canonical count remains **765**. Network observations retained locally: **909**; authorized Azure network rows: **0**. Archive release rows: **0**. Identity/model rows inserted: **0**. Expected post-step table/view counts are 70/32 if every separately authorized step succeeds.

The package includes false approval templates, exact source and artifact hashes, bound SELECT-only postflight checks, transaction/partial-failure handling, candidate logical withdrawal and a refresh sequence. Migrations alone do not justify pointing Power BI to the 765-row production views in place of the 4,450-row local candidate. Schema rollback is never automatic; destructive reversal requires an exact-state reviewed plan. Package manifest SHA-256: `883df9bda2aee44a583b2b0b89b278c37e817ac6dd68a76db1175ee2c58085ae`.

## Validation and evidence

Final suite: **545 tests passed**. Official report JSON validation: **84 files, zero errors**. Static geometry: zero overlaps or out-of-bounds objects. Static schema/geometry checks do not prove Power Query, TMDL/DAX runtime, visible clipping or interactions. The final acceptance receipt supersedes the transient missing-measure failure during concurrent editing.

- [Report QA and 14-gate checklist](../powerbi/KiddeV2UnifiedLocal/QA.md)
- [Every visual and field](../powerbi/KiddeV2UnifiedLocal/VISUAL_INVENTORY.json)
- [Final acceptance and file hashes](../exports/monday_internal_candidate_acceptance_2026-10-03.json)
- [Network canonicalization](NETWORK_CANONICALIZATION_2026-10-03.md)
- [Exact production runbook](V2_EXACT_PRODUCTION_PACKAGE_2026-10-03.md)
- [Independent rating math](../exports/monday_independent_rating_math_2026-10-03.json)
- [Runtime evidence](../exports/powerbi_runtime_probe_2026-10-03.json)

Microsoft documents [Desktop requirements](https://learn.microsoft.com/en-us/power-bi/fundamentals/desktop-get-the-desktop) and [opening PBIP projects](https://learn.microsoft.com/en-us/power-bi/developer/projects/projects-overview). The available Mac environment cannot supply the required Desktop verification. An existing Windows environment was requested; no access details were received during this work.

Automatic approval review previously rejected uploading the review-level CSV to acunningham@truepointagency.com TruePoint OneDrive via Power BI because destination-specific approval was missing. The user explicitly preserved that restriction. No alternate upload or publication was attempted.
