# Finish unattended Kidde publication

## Immediate administrator request after Power Automate failure

The existing-account Power BI refresh remains in place. Power Automate failed
its SharePoint OAuth connection validation twice on November 12; no working
publisher endpoint or GitHub endpoint secret was created. The user asked to
leave Power Automate alone. Do not require a new Power BI workspace merely to
upload the existing SharePoint source.

The smallest Microsoft setup now needed is a **GitHub-to-SharePoint file
publisher**, separate from Power BI refresh:

1. Open [Entra app registrations](https://entra.microsoft.com/#view/Microsoft_AAD_RegisteredApps/ApplicationsListBlade).
   Register a single-tenant app named `Kidde weekly SharePoint publisher`.
   Return its tenant and application/client IDs, never a password or secret.
2. In API permissions, grant the Microsoft Graph **application** permission
   `Files.SelectedOperations.Selected` and provide administrator consent.
   Do not grant `Files.ReadWrite.All` or `Sites.ReadWrite.All` as a shortcut.
3. Grant this app write access only to the **existing file**
   `Shared Documents/Client Files/Kidde/Reporting/Competitor Dashboard/automated-data/accepted-model-data.json`
   on `https://truepointagency.sharepoint.com/sites/TruePointDocuments`.
   Selected scope consent alone grants no file access: the explicit resource
   assignment is also required. Return the drive ID, file item ID and grant ID.
   Confirm this file is not sensitivity-label protected against app-only updates.
   If file-level Selected permissions are unavailable, stop for an explicit
   decision rather than broadening to the entire site.
4. Under Certificates and secrets → Federated credentials, add the GitHub trust
   in `github-federated-credential.json`. It permits only
   `Alex-Cunningham/Kidde-intelligence-hub-`, branch `main`, issuer
   `https://token.actions.githubusercontent.com`, audience
   `api://AzureADTokenExchange`. No long-lived client secret is requested.
5. Keep file version history enabled and preserve the existing model-owner
   SharePoint connection. Leave Power BI's Monday 09:00 Central refresh and
   the current internal model/report IDs unchanged. No Power BI application
   permission or model migration is needed for this limited file-upload setup.
6. Test the app's access to this exact file and rejection of another file. Return
   the non-secret IDs through the restricted project configuration. Engineering
   must then run the prepared fixed-file Graph adapter, read the uploaded bytes
   back, reconcile the source seal and test an actual scheduled model refresh.

Prepared adapter: `tools/release_runtime/sharepoint.py`. It preserves the
accepted row prefix, checks the current parent and ETag, reads back the source,
blocks Amazon additions and never forwards the Graph bearer token to the
SharePoint download URL. It is covered by offline tests; no app-only live
upload has been tested. The full pipeline remains incomplete until source
qualification, persistent cloud release storage, the reporting mirror update
and actual model acceptance are also demonstrated.

A server-side verifier for the refreshed model remains a separate requirement
for automatic end-to-end acceptance. The optional shared-workspace design below
is one way to provide it. Uploading the file alone must not mark a release as
fully accepted or imply that the model has already refreshed.


## Current choice: existing-account scheduled refresh

The user selected the existing account on November 12 and paused Amazon collection.
The dedicated-app approach below is now an optional future design, not a prerequisite
for the chosen Power BI built-in refresh route. The current report may remain in My
workspace for owner-based refresh. No app registration or tenant setting change has
been made.

Created and connection-tested: **Kidde weekly data — existing account**, SharePoint
connector ID `49b9dfed-64c4-4082-a603-d979af3bed84`, signed in as
`acunningham@truepointagency.com`, Organizational privacy. It uses the team site
`https://truepointagency.sharepoint.com/sites/TruePointDocuments`. Gateway access and
code-first credential access were left off.

Created folder: `Shared Documents/Client Files/Kidde/Reporting/Competitor Dashboard/automated-data/`.
The manual seed `accepted-model-data.json` was uploaded and downloaded byte-identically:
SHA-256 `6b6c990e2c55015e936d66ea2fc734b1b6c9cb88c896dcb81848db97b9499e09`.
It preserves 35,465 observations / 23,068 dated 2026. This is a seed, not automated
source delivery.

The live source was independently scripted and backed up on November 12. Its
previous personal OneDrive CSV source was replaced with the team SharePoint JSON
source. Power BI reported “Changes applied to the model”; the cloud connection
mapping was saved successfully. All column metadata and lineage were preserved.
The protected native table remains embedded and was not changed.

The Monday **09:00 Central** weekly schedule is saved under the existing owner,
after the 07:00 collector. Only the existing model-owner failure notification is
selected. The first on-demand refresh completed November 12 at 17:09:21 Central (request
`e194e2db-a05f-4b28-ab0a-a18c1c568a9a`). An independent post-refresh DAX query
reconciled 35,465 rows, 23,068 dated 2026, rating sum 143,086 and 30,745 nonblank
review texts. Protected native remains 4,450 rows / rating sum 12,100. Six report
pages loaded with populated data and no observed model errors. This was a
source-change rendering check, not exhaustive interaction acceptance. A completed
refresh of the same accepted seed does not prove new-review delivery.

GitHub-to-SharePoint delivery and reporting mirror publication still need
implementation and acceptance. Built-in refresh does not itself collect or deliver
review data. Existing-account refresh avoids a new app for Power BI refresh, but
it does not grant GitHub permission to write the SharePoint source file.

## Optional future service-principal route

Prepared November 12, 2026. The user confirmed no existing Microsoft automation app is available and requested this setup for the Microsoft administrator. This document is a configuration request, not a claim that permissions or deployment have been completed. Do not send credentials in chat.

## What exists

Private repository: https://github.com/Alex-Cunningham/Kidde-intelligence-hub-

Current internal report: https://app.powerbi.com/groups/me/reports/b4918716-5cb3-4644-bacd-a541bd3f8935

Current internal semantic model: `0b7a2f44-54b1-4565-a66d-415188d9cad7`.

The current Recovery Observations model source is the approved SharePoint envelope. The protected 4,450-row native table remains embedded. New accepted data must still be published to that envelope before scheduled refresh can ingest it. Do not replace the six-page design with a generated default report. Preserve the current report/model export and existing audience before migration; verify drillthrough and slicers after migration.

## Administrator decisions and actions

1. Select an existing licensed **shared Power BI workspace** for the internal report, or approve creation of a restricted one. The current URL uses My Workspace; Microsoft does not support service-principal access to My Workspace. Confirm the workspace ID and the final report/model IDs after migration. Do not buy capacity or start a trial as part of this setup.
2. Register a dedicated Entra application for Kidde weekly publication. Configure GitHub workload federation using `github-federated-credential.json` in this folder. Its trust is restricted to this repository's `main` branch. No long-lived client secret is needed for the proposed GitHub-to-Entra exchange. The administrator must approve creation of this trust; it has not been created by the agent.
3. Permit the dedicated application's security group to use the required Fabric/Power BI APIs under the tenant's applicable settings. Grant the app only the necessary role in the selected internal workspace. Do not enable access tenant-wide. Do not add broad Power BI delegated/application API permissions as a substitute for workspace and tenant settings.
4. Approve a **dedicated publication folder** under the existing TruePoint SharePoint site `https://truepointagency.sharepoint.com/sites/TruePointDocuments`. Proposed location: `Shared Documents/Client Files/Kidde/Reporting/Competitor Dashboard/automated-data/`. This folder already exists and contains the accepted seed; do not create a duplicate. Give the publication app selected-resource write access to that folder, with the appropriate Microsoft Graph Selected scope and explicit resource grant. Do not grant unrestricted `Sites.ReadWrite.All`. Return the site/drive/folder item IDs and the folder's exact URL. Confirm how the semantic-model owner will read it.
5. Connect a **copy of the current model first** to the reviewed JSON envelope in that folder. `reviewed-source.m` is the proposed Observations query; add `release-metadata.m` as the ReleaseMetadata query using the same exact approved folder parameter. Confirm both evaluate in Power Query and preserve all existing columns, types, measures and relationships. These templates are not yet live-tested. Keep the original embedded query as rollback evidence.
6. Configure the model's SharePoint Online credentials using an approved model owner/connection supported by the tenant. Power BI's source authentication is separate from the app that requests refresh. An API token that starts refresh does not configure source credentials. Validate unattended refresh with the browser and local computer closed. Do not assume GitHub federation can directly replace the connector's stored organizational-account credentials.
7. Return only non-secret IDs in `tools/release_runtime/config/integration.json`: tenant ID, app/client ID, workspace ID, final model ID, approved folder and relevant item IDs. Runtime tokens remain in process memory. Any required secret must be provisioned directly into the approved secret store, not committed or pasted into this document.

## Engineering work that follows setup

- Implement the real Graph publication adapter: stage an immutable release file, verify returned bytes/hash/count, then update the approved current pointer with an ETag precondition. Preserve the previous pointer for rollback. On uncertain upload outcomes, read and reconcile before retrying.
- The Power BI refresh adapter is now implemented in `tools/release_runtime/powerbi.py` with offline regressions. Wire it to the approved workspace/model IDs, a short-lived Power BI token and a durable refresh journal before any live dispatch. Enable the tenant Execute Queries setting for the approved identity; verify the model's RLS/SSO constraints support service-principal queries. It checks the exact refresh request, live release ID/hash, rating/written counts, dated-2026 count, star sum and top/bottom-two counts. Selected retailer/brand populations and six-page interactions still need integration acceptance. HTTP 202 or Completed alone never passes.
- A refresh POST has no supported idempotency key. The adapter commits dispatch intent first. If the response is lost, it stops rather than resubmitting. Reconcile the exact API receipt with an administrator; never infer it from the latest refresh or silently clear the journal. The GitHub runner is ephemeral: its journal must be durably committed before dispatch, not only uploaded as an artifact afterward. That durable journal integration remains pending.
- Connect the private ChatGPT reporting service to the same release. Its current `/api/import` is interactive, owner-bound and pinned to one release. It is **not** a machine ingestion endpoint. Add authenticated machine publication, immutable release loading, exact batch checksums and an atomic active-release pointer; keep existing user authentication and audience unchanged. Review the proposed trust before enabling it.
- Bind the source qualifier to retained evidence, importer first/replay checks, canonical identities and existing hold snapshots. Required-field loss, authentication failures, unknown outcomes and schema drift stop the affected source. Optional text omissions stay null/missing. Never manufacture identities or review text.

## Acceptance required before calling the system unattended

The scheduled job must collect each approved retailer without a browser/Keychain/user session; validate raw bytes and identity/date/product provenance; quarantine conflicts; import only eligible additions into a separate immutable internal release; publish both reporting and model source; refresh Power BI once; verify live counts and metric sums; and retain a tested rollback. A second run of the same evidence must add zero duplicate rows. Test a timeout after delivery and an authentication failure. Preserve Walmart `423286309`, other existing holds, the 4,450-review protected native snapshot and production Azure SQL.

Current source blockers remain separate from administrator setup: Amazon is paused by the user; Target sample limits; Walmart listing provenance; provider identity/product qualification for captured Lowe's/Home Depot/Best Buy; and an unattended Kidde.com feed with explicit submission dates. Completing the Microsoft setup alone does not clear them. Provider allowances expire November 30 and must not silently renew or exceed their existing reservation.

## Official references

- [Power BI service principals and My Workspace limitation](https://learn.microsoft.com/en-us/power-bi/developer/embedded/embed-service-principal)
- [GitHub workload identity federation](https://learn.microsoft.com/en-us/entra/workload-id/workload-identity-federation-create-trust)
- [Selected permissions for SharePoint files and folders](https://learn.microsoft.com/en-us/graph/permissions-selected-overview)
- [Scheduled refresh and source credentials](https://learn.microsoft.com/en-us/power-bi/connect-data/refresh-scheduled-refresh)
- [SharePoint OAuth refresh troubleshooting](https://learn.microsoft.com/en-us/power-bi/connect-data/refresh-troubleshooting-refresh-scenarios)
- [Refresh a dataset in a group](https://learn.microsoft.com/en-us/rest/api/power-bi/datasets/refresh-dataset-in-group)
- [Refresh history](https://learn.microsoft.com/en-us/rest/api/power-bi/datasets/get-refresh-history-in-group)
- [Execute Queries and service-principal limitations](https://learn.microsoft.com/en-us/rest/api/power-bi/datasets/execute-queries-in-group)

### Conditional replacement acceptance

Microsoft's simple `PUT /content` reference does not document an If-Match
guarantee. The adapter therefore refuses mutations by default. Before setting
`conditional_replace_live_verified`, demonstrate that an obsolete ETag is
rejected without changing the approved file, and preserve that result. If the
tenant ignores the condition, use a documented conditional publication design
and repeat the concurrency test; do not merely set the flag. A mocked 412 in
unit tests is not tenant acceptance evidence.
