---
name: kidde-dashboard-maintenance
description: Diagnose and implement requested Kidde dashboard, reporting-site or support-site fixes and features while preserving accepted review data and verifying the deployed result.
---
# Dashboard maintenance

Read `AGENTS.md`, `docs/handover/assets.json` and `docs/handover/TEAM_TRANSFER.md`. Use the exact shipping report/model IDs in that register. Repository Power BI prototypes and the November backup are not the current service definition.

1. Establish the affected page, observed behavior and desired result. Record current filters, dates, release and a reproducible example. Check the live account/tenant and permissions before editing. Use supported local browser Power BI tools for service edits; lack of browser access is a blocker, not permission to extract a session.
2. Inspect lineage, measures, slicer interactions and source freshness separately. A stale source, missing account grant or paused collector is not necessarily a visual bug. Never alter review scores or accepted data as a display fix.
3. Preserve a supported current report/model export when available. If unavailable, record that recovery limitation before risky edits. Make the smallest requested change and preserve unrelated visuals and permissions. Do not delete, publicly share, change billing or migrate ownership under a routine ticket.
4. For code, use a repair branch and relevant tests. For Sites, use the existing project's supported source/publish flow, preserve the audience and authenticate with the maintainer's own account. `tools/support_service` and `tools/reporting_service` are source backups; cloning does not deploy them or copy D1/R2 data or secrets.
5. Save once; reopen the actual object. Repeat the failing steps, exercise filters and drill paths, reconcile a numerical example and check empty states/readability. A patch or green test is not a deployed fix.
6. Update the same shared Word SOP when a control or process changes. See `docs/handover/TEAM_TRANSFER.md` for the asset links and document workflow. Keep screenshot examples dated.
7. For a support ticket, retain requester name/email and request ID. Record completion only after verification. Send an update only through an authorized mailbox and retain the actual sent receipt; reconcile Sent Items before retrying an uncertain send. Preserve the event-driven listener; do not introduce a polling agent.
