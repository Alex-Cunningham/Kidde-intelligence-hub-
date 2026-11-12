# Kidde weekly operations and reporting

Ownership remains under the existing account. Any trained, authorized team member may operate the system using these procedures. No named backup is assigned.

## Live entry points

- Reporting: https://kidde-intelligence-reporting.truepoint-co-5031.chatgpt.site
- ChatGPT plugin: **Kidde Intelligence Reporting**. Use the private plugin in the TruePoint workspace.
- Weekly workflow: https://github.com/Alex-Cunningham/Kidde-intelligence-hub-/actions/workflows/kidde-weekly-collection.yml
- SOP: https://truepointagency.sharepoint.com/:w:/r/sites/TruePointDocuments/_layouts/15/Doc.aspx?sourcedoc=%7B92D85CD2-2068-465E-85FE-8B4EEFB0D82E%7D&action=default

## What is scheduled

The workflow starts Mondays at 07:00 America/Chicago, with manual Run workflow available. GitHub may delay scheduled starts. It runs the isolated `tools/weekly_runtime` code, tests the importer/orchestration, collects bounded public pages from governed Home Depot US, Walmart and Lowe's target manifests, preserves evidence/checkpoints and emits a candidate disposition. It has no SQL credentials and cannot refresh Power BI. All access challenges stop that source; a human must resolve access through the retailer's supported interface. Do not add proxy rotation, stealth tools or CAPTCHA solvers.

This is bounded collection, not a complete-market census. Amazon, Target, Best Buy and Kidde.com are not implemented in this legacy weekly runner. Their data already in the approved reporting release remains available. These four automated adapters are an explicit integration gap, not silent success. Current target mappings are retained from the governed August 31 pilot; adding products needs verified mapping and stable source identity.

## Run and debug

1. Open Actions, choose Kidde weekly collection, then Run workflow on main.
2. Keep Collect enabled for source capture; choose one source when diagnosing.
3. Open the resulting run. Expand the first red step and read its classification.
4. Download the `kidde-weekly-RUN-ATTEMPT` artifact. Preserve raw files and hashes. Read `weekly_run_report.json`, `qa_report.json`, `approval_handoff.json` and source checkpoints.
5. Access denied/HTTP 401/403/429 or a human check requires operator action. Schema/identity/hash conflicts require engineering review. Do not retry an ambiguous write: this collector does not write accepted data.
6. Never interpret a red run as zero reviews. Never interpret a green test step as successful collection.
7. Existing snapshots, quarantines and production SQL remain protected. Candidate promotion and publication of a new reporting mirror are separate controlled operations.

Artifacts remain in GitHub for 30 days; download and archive them in the approved evidence store before expiry. No emails or paid AI calls are configured. Repository administrators control GitHub access; do not make the repository public.

## Reporting walkthrough

Sign in to the private reporting site using the authorized ChatGPT account. The release owner imports the sealed projection once; its 355 batch hashes, full count and source release checksum must match before the release becomes ready. This projection omits review bodies and reviewer names. It retains observation IDs, actual ratings, dates/date basis, listing metadata and governed theme flags.

In ChatGPT, enable Kidde Intelligence Reporting. Ask: “Check reporting status, then create an October 1–31, 2026 report for Kidde versus First Alert at Home Depot and Walmart, grouped by brand and retailer.” The tools are `reporting_status`, `preview_report` and `create_report`. Use explicit dates. The returned private links provide PDF, CSV and JSON. Downloads require the creating user's sign-in; share an exported file only through the agency's approved process.

The site has the same dates, one-competitor selector, retailer multi-select, preview and export controls. No-results cells remain unavailable; there are no score overrides. Metrics distinguish rating observations from written reviews. The reporting mirror is a sealed release, not a live connection to production SQL. A weekly candidate does not become reportable merely because a scrape finished.

## Engineering locations

- `.github/workflows/kidde-weekly-collection.yml`: active schedule and manual job.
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
