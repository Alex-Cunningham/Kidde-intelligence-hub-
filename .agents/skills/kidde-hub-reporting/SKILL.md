---
name: kidde-hub-reporting
description: Produce dated Kidde and competitor PDF or CSV reports through the private reporting service or a verified read-only release, keeping listing benchmarks separate from written reviews.
---
# Release-backed reporting

Read `docs/handover/TEAM_TRANSFER.md` and `docs/handover/assets.json`. Use the reporting site's current permitted account; this skill is not the cloud reporting plugin and installs no account connection.

1. Establish explicit inclusive start/end dates, brands, retailers, grouping and verified model conditions. Never silently use CORE17, eight model pairs or an unapproved 15-SKU list as substitutes for each other.
2. Ask the connected reporting service for status and release freshness. Use its authenticated `reporting_status`, `preview_report`, then `create_report` tools when available; otherwise use the report-builder link in the register. If not connected, explain the missing access and use a separately approved sealed local snapshot only when actually supplied. Do not scrape/import to fill a report gap.
3. Preview the exact conditions. The site's sealed mirror may lag the dashboard. Compare release IDs and actual source dates; do not call a requested end date observed coverage. Unsupported sensor, UL edition or model equivalence conditions require an independently verified listing set or an explicit gap.
4. Ratings count eligible 1–5-star dated destination observations; written-review count requires nonblank review text. Average eligible stars with their actual denominators, not unweighted averages of retailer averages. Keep all-time listing headline scores separate. Unknown scores remain unavailable, never zero or invented replacements.
5. Create PDF/CSV and calculation JSON once. Reconcile the preview with files, inspect the PDF and retain the release, dates, filter population, counts and source links. Downloads remain private to the requesting identity; creating a file does not email or share it.

The hosted reporting service's source is backed up under `tools/reporting_service`. It has no live machine ingestion connection. Installation does not prove team access, transfer its database or activate weekly delivery.

For an approved local snapshot, use the portable read-only engine in `tools/local_reporting/README.md`. Run its report command with explicit snapshot, conditions and new output paths. No original Mac configuration is required. The adjacent manifest must pass verification; installation alone must not seal or import data.
