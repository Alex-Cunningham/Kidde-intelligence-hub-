# Kidde V2 continuation result — October 3, 2026

The sprint advanced from source capture into executable local V2 data, two separate Power BI report projects, and guarded Azure deployment preparation. Seven previously delayed network reports completed during the work and were downloaded, sealed, reconciled, and made usable locally. **This is not a production or client-release completion claim.**

## What exists now

| Layer | Native historical corpus | Network evidence corpus |
|---|---:|---:|
| Distinct source/destination review identities | 4,450 | 909 |
| Local candidate/serving facts | 4,450 | 909 |
| Power BI fact rows | 4,450 | 909 |
| Verified raw evidence bindings | 4,450 | 909 |
| Observed source product keys | 182 | 143, scoped by destination |
| Rating sum | 12,100 | 3,640 |
| Approved canonical model mappings | 0 | 0 |
| Production reviews inserted this sprint | 0 | 0 |

The native corpus retains all recorded moderation statuses: 4,270 approved, 179 rejected, and one pending. Its **UI Posted** dates remain distinct from unverified per-review submission and publication dates. The captured source population was filtered January 1, 2024–October 3, 2026; this is not proof of all Kidde review coverage.

The network fact uses the explicitly labeled CSV **Review Submission Date**, with raw timestamps retained and timezone unverified. Its observed submission months are July 134, August 513, and September 262. Earlier months are unobserved, not zero. Native and network are deliberately separate analytical populations; origin/syndication governance does not yet justify one combined review KPI.

## Power BI artifacts

- Native: `powerbi/KiddeV2Local/KiddeV2Local.pbip`.
- Network companion: `powerbi/KiddeNetworkEvidenceLocal/KiddeNetworkEvidenceLocal.pbip`.

Each project implements Review Performance, Product Comparison, Product Explorer, Customer Voice, Review Explorer, and Insights & Opportunities. Local semantic models provide rating-first measures, monthly metric selection, source evidence, supported filters, and explicit coverage limits. Canonical Model and Generation remain unavailable. Native September 1, 2024 comparisons are descriptive; network evidence cannot support that historical comparison.

The source data is private and ignored by Git. Report definitions reference immutable bundles:

- `data/raw/native_v2_integration/full_v3_2026-10-03` — manifest SHA256 `e2683891f7f72dbd858a2b79ece226174bd0fde789ec20e715a832bfaccf6d41`.
- `data/raw/network_v2_integration/full_v3_2026-10-03` — manifest SHA256 `ea30103eb2b69204c2ffcee5837044e54fdc5ee7c30552de1538cbf257c5821e`.

These are actual PBIP/PBIR/TMDL project files, not dashboard mockups. **Power BI Desktop opening, refresh, rendering, DAX execution, filter synchronization, and drillthrough behavior remain unverified.** Windows Desktop is unavailable on this Mac. A browser import was prepared in the separate My workspace account, but automatic approval review rejected uploading review-level text and identifiers to the signed-in TruePoint OneDrive without destination-specific approval. The pending request covers `ReviewExplorer.csv` (4,450 native records) to `acunningham@truepointagency.com` through Power BI. No cloud report, semantic model, upload, or publication was completed, and the existing client report was not changed.

## Network acquisition and August reconciliation

Existing reports 274793, 274794, 274795, 274797, 274798, 274799, and 274800 became downloadable. No report was created, regenerated, resubmitted, or emailed by this continuation. Seven files contain 2,850 overlapping observations but **776 distinct destination/review identities**. The earlier September sample adds 133 nonoverlapping identities, producing 909. All common fields in overlapping exports agree; optional response columns explain different full-row hashes.

Read-only report configuration inspection established **Content publish date** as the date filter in all seven new reports. That does not make publication, submission, and first moderation interchangeable. The prior September report's filter setting remains outside this new proof. The older September 21 report was checked separately and had no Download latest action, so it offered no additional existing export.

The trusted August workbook benchmark remains 991. The August publish-filter exports contain 516: Home Depot US 358, Walmart 115, Home Depot Canada 9, and Canadian Tire 34. Walmart is six above the benchmark, Canadian Tire is outside its retailer roster, and Amazon/Costco/native coverage is not supplied by these network files. The alternative CSV August-submission cohort contains 513. Matching Home Depot aggregate values alone does not establish matching client eligibility, date rules, or deduplicated originals. **The 991 benchmark remains unreconciled.** The earlier production comparable baseline is unchanged; no new percentage of client completeness is claimed.

A separate Connections UI fallback assessment found 15,504 filtered review cards but no required stable review ID, exact date, or product identity in the inspected detail routes. Those cards were not promoted into governed review rows. Historical acquisition beyond the available exports still requires the already-pending approval for review-level report delivery to `kiddeteam@truepointagency.com`, or another properly entitled source route.

## Amazon evidence

The August workbook explicitly hardcodes 482 Amazon reviews in `YoY Monthly Volume!D9` and `Retailers!B8`. It contains aggregates only: no ASIN roster, source system, row IDs, or source-date definition. A September email uses 482 in a January–August context; both pieces of evidence are retained without replacing the user-supplied August benchmark. Bazaarvoice correspondence says Connections cannot supply Amazon reviews. The missing dependency is the reporting owner's row-level source/export, eligible ASIN/marketplace roster, date and inclusion rules, and permitted analytical use. No outreach was sent and no access restriction was bypassed.

## Azure preparation and remaining gates

Migration 011/012 release scripts, isolated candidate-staging scripts, target/hash-bound approval checks, SELECT preflight/postflight, row expectations, and recovery instructions are prepared. Native staging would add two isolated candidate tables, one batch, and 4,450 quarantined rows; it would not insert canonical reviews or approve product identity. Migration 011 also adds indexes; locking, storage, and performance impact require authorized live validation. Migration 012 serving changes remain a separate approval.

The current portal target was verified as `Kidde-Intelligence` on `kidde-intelligence-sql.database.windows.net`. Query Editor initially reported the database unavailable, then an existing firewall restriction. The allowlist control was not used. No current SELECT schema query ran, and no production SQL or firewall change occurred. October 2 conditional validation is historical evidence, not a substitute for current preflight. Network access, successful live preflight, deployment approval, verified source-date semantics, and governed product identity are distinct remaining gates.

Migration receipts now distinguish SQL execution begun, execution completed with postflight pending, postflight passed, and uncertain execution failure. A committed migration followed by a failed check is not falsely reported as rolled back. Recovery is separately approved and preserves prior definitions and evidence.

## Verification

- Complete workspace regression: **517 tests passed**.
- Isolated checkout assembled from tracked HEAD and the exact new dependencies: **13 new integration/reconciliation tests passed**, independent of unrelated dirty files.
- Native source-to-serving hostile checks: **197 passed**, including date ranges, individual ratings, every source product, empty and single-review populations.
- Network independent checks: **14 passed**, with all 909 original CSV row bindings verified, scoped product keys, date cohorts, rating buckets, blank months, and lineage.
- Standard `jsonschema` validation against official Microsoft schemas is recorded in `exports/powerbi_native_schema_2026-10-03.json` and `exports/powerbi_network_schema_2026-10-03.json`. All 135 schema-bearing files passed (68 native, 67 network), with zero errors. Those receipts bind the checked files and schemas; `exports/powerbi_projects_manifest_2026-10-03.json` also binds the TMDL, builders, and READMEs. The two reports contain 56 and 55 visuals, with four synchronized filter groups repeated across their six pages. This does not validate TMDL/Power Query/DAX runtime execution.

Rating-share formulas were corrected to preserve rating filters and to show zero for an absent star category only when a real nonempty denominator exists. Empty populations stay blank. Independent review also caught and removed an unsupported PBIR setting and inaccurate date-scope wording.

Safe code and metadata are committed separately from all raw reviews, CSVs, SQLite databases, and future embedded Power BI caches. See `exports/latest_handoff.json` and `data/manual/current_state.json` for exact final artifacts, hashes, task states, and next gates. Another owner retains `CODEX-TAXONOMY-001`; this sprint does not claim its mappings approved or its work complete.
