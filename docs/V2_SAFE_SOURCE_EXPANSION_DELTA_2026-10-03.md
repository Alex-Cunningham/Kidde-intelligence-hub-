# Safe source expansion: changes since the Monday candidate

No native acquisition was restarted. The unified Power BI project and completed Monday checklist were preserved: all 103 files pinned by the Monday acceptance receipt are byte-for-byte unchanged. Windows rendering is an acknowledged external dependency; no new runtime probe or Windows access request was made.

## Source evidence and counts

Connections now displays **56,847 reviews** (+1), **7,625 questions**, and **64,472 total content entries**. Its Jan 1, 2024–Oct 3, 2026 date filter displays **15,506 entries**. The filter's date semantics are not proven equivalent to Review Submission Date. This is a displayed population, not an ingested or canonical count. Oldest-first cards show relative dates such as “19 years ago” and include ladders/extinguishers as well as alarms. Exact earliest network date remains unknown.

A bounded 50-card oldest-content pilot was saved with hashes. Cards expose neither stable Review IDs nor exact dates; they remain evidence only. Report inventory was inspected across all 59 saved reports. The existing August report 269533 has no downloadable result; its Generate action would require recipient authorization. No Generate action or external email occurred.

The existing 124-row report 273812 was re-downloaded and rechecked, not discovered as new coverage. It lacks Review ID and Product ID. New content correspondence diagnostics against the retained 909 observations give 119 rows with one candidate match, two with two candidates and three without an exact match. These are not identity links or three new unique reviews. Raw material remains private and excluded from Git.

| Governed population | Current result |
|---|---:|
| Native all-date stable source IDs | 8,920, unchanged |
| Native primary / historical archive | 4,450 / 4,470, separate |
| Network destination observations | 909, unchanged |
| Exact native/network Review ID intersection | 0; does not establish independent origins |
| Additional network-only canonical reviews proven | 0; true unique count unknown |
| Unresolved network original identities | 909 |
| New canonical IDs established this pass | 0 |
| Displayed Connections total less retained destination observations | 55,938, arithmetic only; incompatible scope/grain prevents a coverage claim |

August remains unreconciled against 991. Existing content-publish-window observations remain 516 versus 513 by CSV submission date; neither is compatible proven coverage. The new export diagnostics do not fix missing Amazon 482 rows, Costco rows, Walmart differences, or benchmark date/eligibility rules. The exact source-owner questions and bounded, resumable network acquisition plan are in `exports/network_acquisition_next_action_2026-10-03.json`. The first proposed new batch is August network evidence, followed by monthly Jan2024-present windows after pilot validation. No archive/native restart is proposed.

## Product governance and competitor work

Across 321 distinct native catalog Product IDs, the review package identifies **160 strongest exact brand/model-code candidates spanning 98 model keys**, **8 catalog-category conflicts**, 20 exact-code candidates needing review, one blocked Ring conflict, 78 unmatched typed codes and 54 missing typed codes. Every mapping remains unapproved. Of 98 UPC candidate edges, only 41 are isolated one-to-one edges in the whole product graph; none establishes review identity.

Official Kidde evidence supports the smoke/CO class of RGCUDR-RW, but the conflicting CO-only proposal and August RGUCDR-RW spelling remain blocked. The earlier provisional count of 168 strongest candidates was corrected to 160 after the eight category conflicts were detected.

The source plan documents five manufacturer-supported First Alert comparison candidates, with sensor/lifecycle uncertainties explicit and zero approved mappings or acquired competitor reviews. Amazon's documented Vendor Analytics customerReviews route supplies topic metrics/snippets rather than full review history and has a two-year query horizon; it does not solve the January2024 row-level requirement. Amazon row count remains zero. See `docs/AMAZON_FIRST_ALERT_SOURCE_PLAN_2026-10-03.md` for source URLs and acquisition priorities.

## Deployment QA

Eight defects were corrected: captured-byte hash integrity, live target binding, candidate duplicate/date rejection, canonical/taxonomy invariants before commit, unsafe existing-table reuse, approved baseline enforcement, serving row-grain checks and truncated view-name parsing. Final package is **v4**, superseding v2/v3 for execution review. SQL 011/012 contents are unchanged. The independent reviewer caught the view parser issue; final root verification confirms all package and ten dependency hashes and eight distinct exact view names.

**557 tests pass** (worker full-suite run); root independently verified hashes and unchanged Power BI files. Transaction tests are mocked; no live SQL execution or Azure connection occurred this pass. Exact production approval and fresh schema/constraint/trigger/index review remain required. New approved canonical rows and approved mapping rows remain zero.

Package manifest SHA-256: `58b89003cc47b49b443aacd5de80f7f5bbe0ae54d75181fabca310736ad4de6e`.

## Remaining gates and exact human action

**Next action:** explicitly approve generation of the bounded network CSV pilot and subsequent validated monthly batches, including delivery of review text, Review IDs and product metadata to **kiddeteam@truepointagency.com**, or provide an already-authorized downloadable source export containing those fields. The existing recipient-specific gate remains in force; this plan is not an approval.

Source owners still need to establish network original identity/date scope and supply the Amazon benchmark source. Product/competitor candidates require evidence review by the existing taxonomy owner. Production migrations and isolated candidates retain separate exact-hash approvals. OneDrive upload remains unapproved. Power BI refresh → render → interactions → drillthrough → QA → fixes is preserved for the already-acknowledged Windows environment dependency; no repeated access request is needed.
