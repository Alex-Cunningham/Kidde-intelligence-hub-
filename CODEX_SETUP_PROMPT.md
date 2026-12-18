# Copy this prompt into Codex

Sign into the new host’s accounts, open a local Codex task and copy the entire block below. The repository must remain private. Paid collection and Amazon stay paused.

Use the copy button on this block, or [download the identical plain-text prompt](docs/handover/CODEX_SETUP_PROMPT.txt). See the [full walkthrough](docs/handover/NEW_HOST.md) for the detailed restoration steps.

```text
Set up a complete, independently hosted copy of the Kidde Intelligence Hub under my accounts.

Source repository:
https://github.com/Alex-Cunningham/Kidde-intelligence-hub-

Core backup release (20 ZIP assets):
https://github.com/Alex-Cunningham/Kidde-intelligence-hub-/releases/tag/host-copy-2026-12-15

Azure SQL backup and current setup assets:
https://github.com/Alex-Cunningham/Kidde-intelligence-hub-/releases/tag/azure-sql-handoff-2026-12-18

Keep paid collection and Amazon paused throughout. Do not purchase credits, renew allowances, reactivate billing, call paid providers or scrape Amazon.

1. Download and inspect the package

- Confirm I have authorized access to the private repository.
- Read START_HERE.md, AGENTS.md, docs/handover/NEW_HOST.md, docs/handover/assets.json, docs/handover/AZURE_SQL_RESTORE.md and the current operating manual.
- Create a private repository under my GitHub account. Copy the source and all required branches, especially weekly-provider-state. Preserve its existing ledger, receipts and holds.
- Download archive-index.json and all 20 ZIP assets from the core backup release. Also download azure-sql-archive-index.json and azure-sql-handoff.zip from the Azure SQL release. A clone or source ZIP alone is insufficient.
- Download setup-prompt-index.json, CODEX_SETUP_PROMPT.txt and the current SOP named in that index from the Azure SQL release. Compare their hashes with current main. Use this current prompt and SOP; copies embedded in historical archives or the December 15 release are older records.
- Mirror both releases, their indexes and the current setup assets into private releases in my new repository. Keep the original tags or update the new repository’s references explicitly.
- Verify every archive’s size, SHA-256 and internal manifest using the included tools. Mirror all backup assets into a private release in my new repository.
- Extract into separate, new private folders. Never overwrite an existing production database or copy another person’s credentials.

2. Install and test locally

- Open the new checkout as the Codex project.
- Discover the three repository skills under .agents/skills and follow their instructions. Install them through supported controls if this Codex client requires it.
- Install the documented dependencies and run the doctor, offline tests and restoration rehearsal.
- Investigate failures and fix relevant packaging problems before continuing. Do not weaken authorization, validation or spending controls to make tests pass.

3. Restore Azure SQL under my account

- Follow docs/handover/AZURE_SQL_RESTORE.md. Verify and extract the additional SQL archive into its own new private folder; its payload is under payload/azure-sql. Keep the BACPAC, schema-only DACPAC, inventories, principal exceptions and receipts together.
- Use my own permitted Microsoft account and Azure subscription. Confirm the intended destination and its cost before provisioning a new SQL server/database; no Azure identity or free allowance transfers. Do not change the original database, its settings, firewall or access.
- Create a new empty destination with compatible collation/settings, install the documented SqlPackage/ODBC/Python dependencies, and authenticate through my own supported sign-in. Never copy the original account’s credentials or put secrets in Git or command text.
- Import Kidde-Intelligence-2026-12-18.bacpac only into that new empty destination. A DACPAC alone does not contain the reviews. Save the successful import log; an Online status or accepted operation is not proof of restoration. Stop on conflicts rather than deleting existing tables.
- Run the read-only inventory and comparison tools against the sealed production-inventory-final.json. Require all 59 table counts and data hashes to match, including 15,003 dbo.reviews rows and 62,208 rows across all base tables. Check all 24 views, the computed URL hash, indexes, constraints and identities. Review a read-only SqlPackage DeployReport; never apply a source plan to production.
- The original external Microsoft user imports as a non-login placeholder. Preserve that history and review only the exact principal-exceptions.json difference; do not suppress other differences. Configure my own destination identity and least-privilege access through supported controls, record deliberate destination-only security changes and verify my account can query it.
- Keep SQL separate from the 38,699-row accepted dashboard source and the 35,465-observation reporting mirror. Do not combine them, redirect the shipping dashboard to SQL or infer new collection from the export date. SQL review dates stop November 27, 2026; the latest recorded collection is December 1, 2026.
- Update only my new host’s private connection settings after verification. Test read-only application queries before separately authorizing writers. Retain the original system for rollback. A successful historical restore receipt does not prove my new-account restoration succeeded.

4. Deploy Sites under my accounts

- Use my own permitted ChatGPT/Sites and Microsoft accounts. Discover available tools and workspaces before asking me for information.
- Create new private reporting and support Sites with new project IDs and empty databases. Do not deploy into the original owner’s Sites.
- Follow the documented new-host configuration and preparation tools. Replace original deployment targets and links with my verified destinations.
- Configure required secrets through supported secret stores. Never commit secrets or extract credentials from another account.
- Restore the sealed databases and report objects using the documented administrator restore pages. Verify exact counts, replay safety, access controls and downloads. Disable restore access after acceptance.
- Preserve historical ownership unless an old-to-new identity mapping has been independently verified. Do not expose everyone’s historical requests or reports to all users.

5. Restore the dashboard and reporting

- Publish the current report-and-model PBIX under my Microsoft account into a permitted workspace.
- Put the accepted dashboard source in restricted storage controlled by my account. Update its source mapping, reconnect credentials and configure scheduled refresh.
- Keep the 38,699-row accepted dashboard release separate from the earlier 35,465-observation hosted reporting release. Do not silently substitute or combine them.
- Connect the new reporting Site’s plugin through supported ChatGPT controls. Verify its installation link, reporting status, dated preview and PDF/CSV export.
- Check all six dashboard pages, filters, drill navigation, release totals and rating sums. Complete and inspect an actual refresh.

6. Reconnect support and workflow controls

- Keep support event driven through its webhook; do not introduce periodic model polling.
- Set up a permitted persistent runner under my account where required. Do not assume a closed Codex chat or someone else’s subscription supplies an always-on worker.
- Reconcile durable event history, uncertain jobs and notification receipts before switching consumers. Never run duplicate consumers or replay historical work automatically.
- Verify a harmless support request end to end. Ask for the test recipient and explicit approval before sending a test email; retain its actual delivery receipt.
- Keep paid_collection_paused and amazon_paused true. Do not reset the budget ledger. Run non-spending workflow checks, and distinguish expected collection blocks from successful live acquisition.

7. Complete the handoff

- Update the operating manual and asset register with my new links, setup steps, verified results and remaining limitations. Preserve its formatting, screenshots and clickable navigation.
- Commit relevant changes to my private repository and verify its automated checks.
- Keep the original services intact until replacement acceptance is recorded.
- Continue through all available setup and verification work. Ask only for genuinely required sign-ins, permissions, destination choices or missing information.
- Never claim a deployment, refresh, email or unattended pipeline works without direct evidence. If something cannot be completed, identify the exact blocker and required action.

Finish with my new repository, Azure SQL destination and restore-verification receipt, dashboard, reporting site, support site, plugin installation and SOP links, plus a concise checklist of what passed and what remains blocked.
```
