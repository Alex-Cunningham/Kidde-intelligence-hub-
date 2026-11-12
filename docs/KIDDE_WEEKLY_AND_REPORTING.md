## Unattended integration continuation — November 12

The weekly system is still **not end-to-end ready**. The user requested completion and confirmed that a Microsoft administrator must provision the missing automation identity. [The exact administrator setup](automation/MICROSOFT_ADMIN_SETUP.md), branch-bound federation configuration and a reviewed-source query template are prepared. None of that access or model migration has been applied.

`tools/release_runtime/` now contains an isolated immutable database/release engine, publication outbox, restart reconciliation and an HTTPS Power BI refresh/live-metric adapter. The refresh adapter is offline-tested and is not enabled in the weekly workflow. It requires administrator setup, a changing model source and a durable pre-dispatch journal. Graph source publication and reporting-service machine publication remain unimplemented. The engineering workflow records passing tests separately from actual readiness; filling in permission IDs alone cannot clear the live-acceptance gates.

A prepaid Target probe returned eight cards, only two dated 2026. One has literal text/date/rating matching an existing Target identity; the other matches an Amazon review and lacks original/syndication context. Neither was imported. The provider documents an eight-card ceiling with no pagination. Amazon's exact reviews endpoint was refused by the existing key restriction. The user approved adding that endpoint; the website's endpoint picker did not apply the selection, so the key remains restricted. The refusal was narrowed to the Amazon route using hash-verified original evidence; healthy API.SH routes remain usable. Original dispatches and all reserved credits remain unchanged. No blocked Amazon retry was made.

The accepted release remains `rebuilt-35465-nov11`, 35,465 overall / 23,068 dated 2026. Production SQL, Power BI and the protected native snapshot were not changed. No subscription was reactivated, allowance reset or new purchase made.

## Visual operating guide — version 1.3.1

The shared operating manual now includes 12 question-based quick links, 23 linked sections, return navigation and 20 annotated screenshots. Dashboard controls, report generation, GitHub runs, logs, artifacts, checkpoints and safe repair procedures are illustrated. The editable source, unchanged screenshot originals, annotations and document are backed up in `docs/operating_manual/`. This is documentation only; source qualification and release gates remain in effect.

The November 12 reference-format edition applies TruePoint branding from the supplied SOP: logo, Aptos text, blue-green headings and branded footer. The existing shared document's downloaded bytes match the authored file, and Word Reading View shows the new branding. If the editing canvas shows the prior layout, use View → Reading View. The builder reapplies this format on future edits. The guide's older implementation register is dated evidence; use this walkthrough and the current readiness artifact for later engineering changes.

# Kidde weekly operations and reporting

Ownership remains under the existing account. Any trained, authorized team member may operate the system using these procedures. No named backup is assigned.

## Live entry points

- Reporting: https://kidde-intelligence-reporting.truepoint-co-5031.chatgpt.site
- ChatGPT plugin: **Kidde Intelligence Reporting**. Use the private plugin in the TruePoint workspace.
- Weekly workflow: https://github.com/Alex-Cunningham/Kidde-intelligence-hub-/actions/workflows/kidde-provider-weekly.yml
- SOP: https://truepointagency.sharepoint.com/:w:/r/sites/TruePointDocuments/_layouts/15/Doc.aspx?sourcedoc=%7B92D85CD2-2068-465E-85FE-8B4EEFB0D82E%7D&action=default

## What is scheduled

The active **Kidde prepaid provider capture** workflow is [.github/workflows/kidde-provider-weekly.yml](../.github/workflows/kidde-provider-weekly.yml). It starts Mondays at 07:00 America/Chicago; GitHub can delay starts. Manual dispatch defaults to validation only. Enable Collect explicitly for a paid-provider request within the existing finite prepaid allowance. The legacy browser collector stays manual, with its original source access holds intact.

The current pilot requests page one of three exact retained listings: API.SH Lowe’s 1000456461, API.SH Best Buy 6633005, Scavio Home Depot 337593875. It is not all-product coverage or a complete weekly delta. Scavio Home Depot uses nonchronological photoreview order. Walmart listing 10099167 stays blocked for missing provenance. Amazon, Target and Kidde.com have no enabled unattended adapter. BlueCart and RedCircle remain deactivated.

Cloud pilot [43266759995](https://github.com/Alex-Cunningham/Kidde-intelligence-hub-/actions/runs/43266759995) passed 37 provider tests, returned 60 schema-valid records (55 dated 2026), and reported four credits used. Original response hashes were independently checked after artifact download. **Zero additions were accepted**. The workflow correctly reports partial or unqualified scope as red. The existing 52 weekly tests also pass.

## Run and debug

1. Open Actions → **Kidde prepaid provider capture** → Run workflow on main. Keep Collect off to validate without requests; choose one route when investigating.
2. For capture, enable Collect. Read `provider_run_report.json` in the `kidde-provider-RUN-ATTEMPT` artifact, then each route’s `evaluation-01.json`, `session.json` and `response-01.json`. Archive original files and hashes before the 30-day artifact expiry.
3. An existing shared financial ledger reserved **40 API.SH units and 40 Scavio units** for this integration. `config/allocation.json` binds those reservations. The private `weekly-provider-state` branch commits dispatch intent before every provider request. This is a subdivision of existing funds, not a new credit pool. Unknown/failed requests keep consuming their reserved upper bound.
4. **The allocation expires November 30, 2026 at 00:00 UTC.** It cannot renew or reset itself. API.SH’s observed key expires December 4; Scavio is set to cancel with access through December 3. No purchases, automatic recharges, overages or subscription reactivation are configured.
5. HTTP access/quota errors, redirects, server errors, missing or excessive charge evidence and unknown outcomes block the provider. Schema failures hold their route. A `dispatching` record without a verified result blocks the same provider across later runs. Do not use Run again, delete state, extend expiry or reset counters as a remedy.
6. Have an authorized technical operator reconcile the exact request and original evidence with provider usage. Review any proposed state correction and preserve prior history. Do not blindly replay an ambiguous outcome. Keep credentials encrypted in GitHub Actions secrets; never paste them into logs, docs or code.
7. The two deployed secrets are `KIDDE_APISH_EVALUATION_KEY` and `KIDDE_SCAVIO_EVALUATION_KEY`; their transfer to this private repository was specifically approved. No source cookies, browser sessions or SQL credentials are deployed.
8. Source identity, own-product attribution, syndication, date basis, optional-field semantics and deduplication remain mandatory before candidate ingestion. Existing holds remain. Accepted SQL, Power BI and the reporting mirror are not changed by this collector.

## Remaining integration gates

Qualify the three observed feeds; expand verified listing scope beyond this pilot; resolve Walmart provenance; establish supported unattended Amazon, Target and Kidde.com routes; connect qualified candidates to separately approved immutable reporting releases. The full acquisition-to-reporting system is **not yet unattended end to end**.

## Reporting walkthrough

Sign in to the private reporting site using the authorized ChatGPT account. The release owner imports the sealed projection once; its 355 batch hashes, full count and source release checksum must match before the release becomes ready. This projection omits review bodies and reviewer names. It retains observation IDs, actual ratings, dates/date basis, listing metadata and governed theme flags.

In ChatGPT, enable Kidde Intelligence Reporting. Ask: “Check reporting status, then create an October 1–31, 2026 report for Kidde versus First Alert at Home Depot and Walmart, grouped by brand and retailer.” The tools are `reporting_status`, `preview_report` and `create_report`. Use explicit dates. The returned private links provide PDF, CSV and JSON. Downloads require the creating user's sign-in; share an exported file only through the agency's approved process.

The site has the same dates, one-competitor selector, retailer multi-select, preview and export controls. No-results cells remain unavailable; there are no score overrides. Metrics distinguish rating observations from written reviews. The reporting mirror is a sealed release, not a live connection to production SQL. A weekly candidate does not become reportable merely because a scrape finished.

## Engineering locations

- `.github/workflows/kidde-provider-weekly.yml`: active finite prepaid schedule and manual job.
- `tools/provider_runtime`: existing provider clients, immutable evidence and cloud escrow tests.
- `.github/workflows/kidde-weekly-collection.yml`: legacy manual browser diagnostics only.
- `tools/weekly_runtime/config/weekly.yaml`: portable limits; source target manifests under config/targets.
- `tools/weekly_runtime/src/weekly_agents/collection.py`: collector and challenge stop handling.
- `tools/weekly_runtime/tests`: offline regressions and fixtures.
- `tools/reporting_service`: source backup of the private Sites reporting app; deployment manifest pins project ID.
- Sites source repository is the publication authority for the hosted app. Follow the Sites source workflow to publish changes; copying these files into GitHub alone does not redeploy it.

## Completion standard

An unattended refresh is complete only after actual source capture, schema/identity checks, duplicate replay, candidate reconciliation, approved release publication, live report count checks and download verification. Until four missing adapters and candidate-to-report promotion are implemented and accepted, the system is not fully unattended end to end.

## First cloud pilot

Run 43256958235 passed all 50 original regression checks and preserved its blocked-source artifacts. Home Depot and Lowe's returned HTTP 403; Walmart presented a human-verification challenge. No source observations were accepted. A run-manifest scope defect was also found and corrected with a regression test (51 checks now). Do not repeat the blocked retailer requests to test this correction; use validation-only dispatch. These access restrictions prevent unattended cloud acquisition until a supported provider feed or authorized accessible runner is established.

Validation-only run 43257730916 passed with the corrected 51-test suite and no retailer requests. Live hosted reporting passed 75 numerical comparisons against the sealed projection, and both browser and ChatGPT report creation were exercised. The operating guide is version 1.1, uses team roles and assigns no named backup. Ownership remains with the existing account.

Cloud access holds are now persisted per source in tools/weekly_runtime/config/weekly.yaml under cloud_access_holds. Scheduled GitHub-hosted runs emit BLOCKED artifacts without retrying those retailers. The hold applies only to that runner/source combination; it does not pause unrelated authorized ingestion. Clear a source hold only after a permitted access route is verified. A new integration regression proves held sources make zero network calls; 52 local tests pass.
