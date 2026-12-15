# Team transfer and installation

Use [Start here](../../START_HERE.md) for the first Codex session and [assets.json](assets.json) for exact live IDs. This guide prepares the existing private repository for team ownership. No account, audience or live data has been transferred by adding these files.

## What is included

| Resource | Portable content | What must be connected or transferred separately |
|---|---|---|
| Collection | Guarded provider runtime, parsers, tests, schedules and collection skill | Permitted feeds, qualification, prepaid authority and provider credentials |
| Dashboard maintenance | Maintenance skill, lineage IDs, dated November recovery PBIX/model/report definitions and screenshot SOP | A fresh supported export and the live report/model/connection in My Workspace |
| Reporting | Current hosted source export, reporting skill, schema and calculation tests | Private cloud-plugin access, D1 data, R2 downloads and a permitted publishing identity |
| Request desk | Current source export, migrations, signed webhook and portable listener configuration | Live ticket database, attachments, fresh webhook credentials, persistent runner/browser and mailbox |
| SOP | Current shared document revised for installation and cutover, existing screenshots and linked contents | SharePoint access and verification by another teammate |
| Review data | Existing SharePoint accepted-source link and retained historical recovery package | Complete local acquisition evidence/stores, current accepted release seals and controlled backups |

The repository includes historical prototypes for engineering context. Only report `b4918716-5cb3-4644-bacd-a541bd3f8935` and model `0b7a2f44-54b1-4565-a66d-415188d9cad7` identify the shipping system. The archived November 11 PBIX is not a fresh copy of that system.

## Install on another computer

Use your own GitHub and Microsoft/ChatGPT accounts. Clone this private repository; select the local checkout in desktop Codex. Read START_HERE.md and run the doctor and tests. Python 3.12+ is sufficient for the stdlib acquisition/release checks. Node 22.13+ is needed for support tests and the event listener. Reporting-site builds also need the dependencies pinned in its package lockfile; install them only when working on that site.

The three repository skills are discoverable from `.agents/skills/`. Their instructions use paths relative to the checkout. No user-home configuration, secret or database is installed. If the client needs an explicit install, use its supported skill installer with the exact paths `.agents/skills/kidde-review-collection`, `.agents/skills/kidde-dashboard-maintenance` and `.agents/skills/kidde-hub-reporting`. Start a new turn afterward. Do not interpret the local skill as an installed cloud plugin.

Run `python3 tools/team_handover/hub.py readiness --output PATH` for the configured delivery gates. Nonzero is expected while delivery is incomplete. `control-check --run-id FRESH_ID` additionally reads the private GitHub ledger and needs your GitHub access, but never calls providers. Keep its artifacts in a private working folder.

## Review collection and accepted imports

Paid collection is explicitly blocked by the user's December 15 decision; the prepaid reservation expired November 30 UTC. Amazon is independently paused. Installation and ownership transfer do not renew either. Do not change allocation dates, discard receipts or reset the control branch. See the recovery guide for the exact account/source holds.

No automatic import is enabled by this package. The weekly engine requires genuine source identities, product/date evidence, complete historical holds, sealed normalized rows, importer first/replay receipts and approved parent-release metadata. A response with a valid schema is only captured evidence. Do not invent IDs, review bodies, qualification flags or dates to make a route pass.

Before publication, reconcile the current accepted SharePoint bytes and retained acceptance receipt. The runtime's original 35,465-row seed is stale. The retained December 1 acceptance has 38,699 rows; the file's December 15 metadata still shows a December 1 modification, which is not a new content or dashboard verification. Never replace a newer accepted file with the archived seed. Keep production Azure SQL and the protected native snapshot separate.

## Transfer the sites

Source export is complete for reporting and support. Their source commits and live URLs are in assets.json. Hosted databases, R2 objects, secrets, private-plugin grants and per-user identities are not part of a source checkout.

1. Choose the team-controlled destination and permitted maintainers. Existing audiences remain unchanged: support is workspace-wide; reporting was observed with a custom owner-only audience. Do not publicly publish them or widen access as a shortcut.
2. Use supported Sites ownership/sharing controls when available. If ownership transfer is unavailable, create a permitted new Site or remix under the team destination with the supported Sites tool. A remix copies source; it does not establish data migration. Preserve current services until the replacement is verified.
3. Export each D1 database and each R2 object set through an approved administrative export. Store these in restricted team storage, with hashes and schema versions, not in a public repo. Include reporting releases, batches, observations and report ownership; include support tickets, contact fields, leases, webhook/notification receipts and screenshots. Retain all audit history. Never dump session credentials.
4. Apply migrations only to a new empty database. Import the sealed exports and verify exact table counts, hashes, foreign keys, private user access and representative downloads. Sites user IDs are per-Site; verify the mapping rather than assuming the same IDs on a new Site. Old downloads and ticket links need an explicit migration/retention plan.
5. Re-provision fresh secrets directly in the team's secret store. Do not export existing secret values. Configure the reporting import authority, app identity, plugin connection and support admin account for the destination. See `tools/support_service/PORTABILITY.md` for the new fail-closed administrator setting.
6. Use the supported Sites build/save/deploy tools. Preserve the existing host and audience unless the approved migration changes them. Source export and offline tests are not deployment evidence. Verify preview, PDF/CSV, signed-in user isolation, ticket submission, webhook delivery and actual result persistence before cutover.
7. Stop the old request consumer before enabling a new one. Transfer/reconcile its durable event history and uncertain jobs; do not replay them. Perform one harmless end-to-end test, then update the dashboard and SOP links. Keep the old destination available for rollback until acceptance is recorded.

### Support processing and mail

The event listener waits for encrypted push notifications; it does not run a model every 15 minutes. A team-controlled persistent desktop runner is still needed for browser-dependent repairs. It needs its own permitted account, supported browser controls and available Codex model. The current Mac listener and existing Pro usage do not move with this repository. Do not enable a second consumer or a new paid service during installation.

The portable source removes the creator's fixed administrator email and machine-specific launch paths. It also removes the historical account-token extraction publishing helper. Configure a team admin through `SUPPORT_ADMIN_EMAIL`; no configured admin means the portable service fails closed. These changes are not deployed to the existing Site.

Completion email is not accepted merely because a ticket says verified. Reconnect an approved mailbox, reconcile Sent Items for uncertain sends, send one permitted test update and retain the actual message receipt. Keep pending history; do not bulk-send it or claim receipt without evidence.

## Transfer GitHub and Microsoft ownership

The user selected this existing private repository for packaging. Transfer to an organization is prepared, not performed. When a destination is named, use GitHub's supported repository transfer, preserve privacy, collaborators, Actions, branch protection, the separate control branch and run history. Check the destination's policies and secret availability afterward; do not assume they transfer unchanged. Recreate or rotate credentials through the team secret store without exposing them.

GitHub federation binds the exact owner/repository/branch. A repository transfer changes that identity: update the Entra federated subject deliberately and test least-privilege access before any publication. A redirecting GitHub URL does not repair federation trust. The Microsoft setup guide provides the selected-file publisher design; it is not connected today.

For Power BI, obtain a fresh supported report/model export first. My Workspace is tied to the existing owner. Select a permitted team workspace and publish the validated report/model using supported Power BI controls, preserving measures, source mapping, protected native data, filters, interactions and access. Reconnect the SharePoint source and scheduled refresh with a maintained work identity. No license, tenant setting or capacity change is part of this package. See [Microsoft's supported PBIX download guidance](https://learn.microsoft.com/en-us/power-bi/service-export-to-pbix). If download is unavailable, record the limitation rather than deploying an old PBIX as current.

Test all six pages, exact release and metric sums, Compare-to-Reviews navigation, slicers, empty groups, report creation and a completed scheduled refresh. Update IDs in assets.json, integration config, site links, skills and the SOP only after the new objects are verified. Keep original objects for rollback; do not delete them during preparation.

## Preserve assets still on the original Mac

The repository does not yet contain the complete local evidence archive or acquisition stores. Before retiring the Mac, inventory those locations, raw captures, normalized batches, holds, accepted release receipts and durable support event state. Do not bulk-copy home folders or credential stores. Seal approved data archives with hashes, row counts, release/date coverage and restore instructions; store them in restricted team SharePoint/object storage. Restore on a clean machine and reconcile before declaring the system independent of the original Mac.

## Keep the Word guide current

The shared current SOP is the v2.1-named file in the Competitor Dashboard folder; its file name can remain unchanged while its content version advances. Use the exact file ID in assets.json rather than the retired document link. Download the current file first, preserve its styles, bookmarks and screenshots, edit the relevant procedure and save a new version of the same item. Render/check the document, validate internal links and inspect updated screenshots. Download it again and compare its content/hash with the intended version. The GitHub DOCX is a downloadable backup; keep both in sync.

## Handover acceptance

A teammate using their own account must clone the repo, discover the three skills, pass offline checks, open the permitted dashboard/reporting/support links, reproduce a report and recover a test failure. Live handover additionally requires the data restore, new ownership/access, event consumer cutover, confirmed email, publisher/import integration and a real qualified release verified in reporting and Power BI. Keep each result and receipt separately. Until these pass, record preparation as preparation and leave transfer_complete false.
