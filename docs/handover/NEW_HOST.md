# Copy the system to a new host

For a ready-to-send message, use [the exact handoff instructions](../../HANDOFF.md).

This is the selected handoff: keep the package in the existing private repository, then let the next host create their own private copy. No original service is retired until the replacement passes the checks below. Paid collection and Amazon remain paused.

## 1. Get the code AND the backup assets

1. Use the current `main` branch for installation code, rather than the automatic historical “Source code” ZIP on the backup release. Open [the private repository](https://github.com/Alex-Cunningham/Kidde-intelligence-hub-) while signed in with an authorized GitHub account.
2. Create a **private** repository in the new host's account. Copy all branches with supported GitHub/Git tools, including `weekly-provider-state`. Download ZIP copies of source alone omit this separate control branch. Do not overwrite or initialize a fresh spending ledger.
3. Open [the December 15 backup release](https://github.com/Alex-Cunningham/Kidde-intelligence-hub-/releases/tag/host-copy-2026-12-15). Download `archive-index.json`, `CODEX_SETUP_PROMPT.txt` and **all 20 ZIP assets**. A fork, clone, template or source ZIP does not copy release attachments, Actions secrets, service accounts or live Sites databases.
4. Mirror these exact assets into a private release in the new repository. Compare file sizes and SHA-256 values against the index before relying on that copy. Keep the archive index and each archive's internal `manifest.json` together. About 6 GB of downloads and roughly 30 GB of extracted evidence require adequate disk space.
5. Open the new repository checkout as a local Codex task. Python 3.12+ and Node 24 are used by the checks. Run the doctor and offline tests in START_HERE.md. No paid requests or live imports are part of installation.

For each asset, Codex uses the included verifier. Pick its exact SHA-256 from `archive-index.json` and an empty extraction path:

```sh
python3 tools/team_handover/archive.py verify --archive PATH/core-system.zip --sha256 HASH_FROM_INDEX --extract PRIVATE_NEW_FOLDER
```

Extract each archive into its own new folder. Never unzip over a production database. The core files are under `payload/core`; saved report objects are under `payload/report-objects`. Evidence archive aliases retain their original relative paths. `provenance-supplement.zip` supplies 25 files held by an earlier over-broad credential scanner; its paths match their original archive aliases. One captured HTML file containing a credential-like value remains excluded. Credentials, caches and transient database files are deliberately excluded; re-authorize services under the new host instead. There was no original `migrations` directory to archive; supported site schemas remain in the source checkout.

## Azure SQL is an additional required supplement

For independent SQL hosting, also download and mirror the [December 18 Azure SQL backup](AZURE_SQL_RESTORE.md), its index and verification receipt. The original 20 archives did not contain this live database. The new supplement restores 59 tables and 24 views, with 15,003 rows in `dbo.reviews`; all data hashes and application objects passed a separate Azure restore. Follow the linked restore procedure into a new empty database under the new account. The original external user becomes a non-login placeholder and needs deliberate destination identity binding. Do not point the shipping Power BI report at this SQL copy: its accepted SharePoint source remains separate. Paid collection and Amazon stay paused.

## 2. Ask Codex to prepare the new installation

Open [the exact copy-and-paste setup prompt](../../CODEX_SETUP_PROMPT.md), or download its [identical plain-text version](CODEX_SETUP_PROMPT.txt). The Azure SQL release also publishes this current prompt and SOP, sealed by setup-prompt-index.json. Download and mirror those current setup assets; the December 15 release and embedded archive copies retain older versions. Paste the entire prompt into a local Codex task while signed into the new host’s accounts. The same full text is in the Word SOP under “Copy the exact setup prompt into Codex.”

Repository skills are in `.agents/skills/`: `kidde-review-collection`, `kidde-dashboard-maintenance`, `kidde-hub-reporting`. Open a fresh Codex turn after cloning. These are local callable instructions, not a transferred subscription or installed cloud plugin. Use your own supported model entitlement and service connections.

## 3. Restore Power BI and the accepted dashboard data

The core archive contains:

| Item | Backup meaning |
|---|---|
| `Kidde-Shipping-2026-12-15.pbix` | Fresh supported download of the shipping report **and its model**, December 15. Six visible dashboard tabs; additional retained definitions exist inside the file. |
| `accepted-model-data.json` | Current accepted SharePoint source, release `usi-verified-2026-12-01`, 38,699 rows. Its source was last modified December 1; this is not newly collected December 15 data. |
| `rebuilt-nov11.sqlite3` and manifest | Sealed historical local reporting mirror, including retained review text. Preserve its adjacent manifest. |
| `reporting-hosted.sqlite3` | Logical backup of the **earlier reporting service**: 35,465 observations, one release, 355 import receipts, six saved reports. This is not the 38,699-row dashboard source. |
| `support-hosted.sqlite3` | Two saved requests, six events, one runner record, one webhook delivery and two nonce-history records. No attachments existed in this export. |
| Acquisition and support-history stores | Consistent snapshots of the acquisition queue, campaign budget and durable event history. Evidence/candidates are not accepted dashboard reviews. |

Publish the PBIX under the new host's own Microsoft account using supported Power BI controls. A PBIX with data does **not** remove its old SharePoint connection. Put the accepted source in restricted storage controlled by the new host; change the source mapping to that exact file, reconnect credentials and configure refresh under the new account. Preserve native snapshot protections, measures and lineage. A Pro license/workspace permission may be required; this package does not buy or transfer a license.

Verify all six pages, filters, Compare-to-Reviews navigation, exact release/count/sum measures and one completed refresh. Reconcile against the accepted envelope, not the earlier hosted reporting projection. Do not point the report to an old seed merely because it is easy to restore. A new unattended file publisher still needs a permitted Microsoft connection; copying this package does not solve that existing integration gap.

## 4. Prepare new Sites and their restore payloads

Use Sites' supported creation/publishing tools in the **new account** to create two owner-only Sites with empty databases, one reporting and one support. Get their new project IDs and URLs. No ownership-transfer tool was available for the original Sites. Do not publish a replacement under the original IDs.

Copy `tools/team_handover/new-host.example.json` into a private working folder and fill in the new repository, both project IDs, both HTTPS site URLs, the verified Power BI URL, a new manual URL and an authorized `@truepointagency.com` administrator email. Do not add credentials. The helper refuses the original repository and Site IDs. Keep both Sites private until restore and access tests pass.

```sh
python3 tools/team_handover/prepare_new_host.py --config PRIVATE_CONFIG.json --core EXTRACTED_CORE/payload/core --report-objects EXTRACTED_REPORTS/payload/report-objects --output NEW_PREPARED_FOLDER
node tools/team_handover/rehearse_restore.mjs NEW_PREPARED_FOLDER
```

The rehearsal uses isolated local databases and object storage; it makes no network requests. It checks row counts, duplicate replay, tampering and unauthorized access. It does not establish a cloud deployment. The prepared folders are `reporting-site` and `support-site`.

Set `RESTORE_ADMIN_EMAIL` in **both new Sites** and `SUPPORT_ADMIN_EMAIL` in support, through supported secret/environment settings. No configured administrator means access fails closed. Keep secrets out of Git. Build each prepared Site using its pinned dependencies and supported Sites deployment procedure, apply its schema migrations to the new empty database, save the source version and deploy privately. Do not use a home-folder credential extraction script.

While signed in as that administrator:

1. Open the **new reporting URL** followed by `/api/restore`. Choose `reporting-restore-payload.json`, then **Restore or resume**.
2. Open the **new support URL** followed by `/admin/restore`. Choose `support-restore-payload.json`, then **Restore or resume**.
3. Keep the page open until it reports `verified: true`. The uploader sends sealed small batches and checks receipts. Re-selecting the same payload safely resumes; changed bytes and nonempty conflicting destinations are rejected. Do not reset a destination to hide an error.
4. Confirm reporting has 35,465 observations, 355 import batches, one release, six reports and 12 PDF/CSV objects; support has two requests, six events and one webhook delivery. Its new runner remains paused. Old runner/nonce history is retained in the archive, not activated.

The 12 saved report files were regenerated from the six saved calculation records. Original R2 bytes were not directly compared; test representative PDF/CSV downloads before acceptance. No support screenshots were missing: attachment count was zero.

Sites user IDs are specific to each Site. Preserved historical owners are not guessed or reassigned by email. After verifying an old-to-new identity mapping, supply it explicitly in `verified_identity_map` before preparing a fresh empty destination. If no mapping is supplied, historical reports remain under their original IDs and are not promised to a new user; their retained files stay in the private archive. New-user privacy must be tested separately. Never grant every user access to every historical request as a workaround.

After restore acceptance, remove `RESTORE_ADMIN_EMAIL` to disable the restore page. Preserve the payload seals and receipts privately. Publish/share only to the approved team audience after testing ordinary-user isolation. Do not expose the archive publicly.

## 5. Reconnect reporting and support under the new host

Create/connect the reporting plugin for the new Site through the supported ChatGPT plugin/Sites controls. The original private plugin's URL or grant does not transfer. Add the verified new plugin link to the new site's report instructions and SOP. Test reporting status, a constrained preview and PDF/CSV output using the restored release; the earlier reporting release must stay clearly distinct from the dashboard source until a separately qualified update reconciles them.

Configure the support webhook with fresh destination credentials and a permitted persistent runner. Follow `tools/support_service/PORTABILITY.md`, `WEBHOOK_RUNBOOK.md` and `RUNBOOK.md`. It is event driven; no periodic model polling is needed. A closed Codex chat or a copied Pro subscription is not a persistent runner. Browser-dependent changes still require permitted desktop access on the new host's machine/runner. There is no proven cloud replacement for those local browser actions in this package.

Retain the archived durable event history. Reconcile outstanding leases, uncertain jobs and notification receipts before enabling a new consumer. Stop the old consumer before starting its replacement; do not run both against the same queue. Reconnect an approved mailbox and send only an explicitly permitted test. Verify Sent Items and an actual receipt before retrying an uncertain completion email. Do not bulk-send historical notifications.

## 6. Recreate the paused workflow controls

Retain `weekly-provider-state` and its complete ledger. Repository forks/copies do not include Actions secrets. Re-authorize fresh provider and Microsoft connections under the new host only when permitted; never copy secret values from the old Mac. GitHub federated trust names the exact owner/repository/branch, so the Microsoft administrator must update it for the new repository when that publisher is configured.

Keep `paid_collection_paused: true` and `amazon_paused: true`. The prepaid reservation expired November 30 and the user declined renewal on December 15. A new repository does not renew that approval. Enable only non-spending engineering checks during setup. An expected blocked collection run is not proof of unattended acquisition, imports or dashboard publication. Existing source qualification and Microsoft publishing gaps still prevent that claim.

## 7. Acceptance before retiring the old host

Record each check, date and result in the new repository:

- All 20 assets downloaded, SHA-256 verified and mirrored privately; source and separate control branch copied.
- New PBIX report/model and SharePoint source are controlled by the new account; six-page interaction and completed refresh match the accepted release.
- New Sites are privately deployed; exact database counts, representative downloads, ordinary-user isolation and any verified historical identity mapping pass.
- New reporting plugin is discoverable and generates the requested dated report from the expected release.
- One harmless support request passes webhook delivery, repair verification and permitted email receipt without duplicate processing; durable history is retained.
- New workflow configuration uses its own permitted connections; spending and Amazon remain blocked.
- New URLs, owners of service connections and any remaining limitations are recorded in assets.json and the shared Word SOP.

The December 15 package proves recoverable backups and an offline restore rehearsal. It does not prove these future new-account acceptance checks. Keep `transfer_complete: false` and retain the original system until they pass.

## Fresh-download acceptance and repeat test

The [December 18 current-prompt run](https://github.com/Alex-Cunningham/Kidde-intelligence-hub-/actions/runs/50339541131) passed on clean hosted Linux: current Markdown/plain-text/Word prompt equality, published SOP seals, all **21 backup ZIPs and 51,984 sealed files**, local database restoration, clean site builds and PDF/CSV export. The SQL supplement passed its BACPAC integrity/model checks and replay of the sealed all-table/view restore evidence. This run did **not** perform a fresh native Azure SQL import or a new-account live deployment. See the [current receipt](verification/fresh-host-2026-12-18.json); the December 15 result below is retained history. Paid collection and Amazon remained paused.

The [December 15 clean-host run](https://github.com/Alex-Cunningham/Kidde-intelligence-hub-/actions/runs/49649150839) passed downloads, all archive-member seals, database restore, clean site builds and local report export. See the [full receipt](verification/fresh-host-2026-12-15.json). All 20 ZIP assets (5,981,484,749 bytes) and 51,960 files were verified on hosted Ubuntu using a temporary GitHub read token, without Mac files or original Microsoft/Sites/provider credentials. The exact setup prompt was also downloaded and compared.

To repeat, enable Actions if the new fork has them disabled, then choose **Actions → Kidde fresh-download handover acceptance → Run workflow**. The quick runtime job must pass before the full-asset job begins. Both jobs verify the current released prompt/SOP and the additional Azure SQL ZIP; the full run checks 21 backup archives. SQL validation checks the downloaded BACPAC and replays the sealed native-restore evidence; it does not execute a fresh Azure import. New-account Azure restore and identity binding still need the new host’s Microsoft sign-in. Inspect both jobs and download fresh-host-acceptance-report. Do not interpret the smaller runtime-only smoke receipt as verification of all 20 archives. The workflow needs repository-read access to its mirrored private release, but no provider or live-site secrets.

The test caught and corrected the extracted core path, complete-module artifact validation and the new-host result-link binding. The correct path is `payload/core`. Site completion tests use rollback-only fixtures and retain the original restored history. Independent-account publication, permissions, plugin installation, Power BI refresh and actual support/email delivery remain pending until the teammate signs in. Paid collection and Amazon remain paused.
