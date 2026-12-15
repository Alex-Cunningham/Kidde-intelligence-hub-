# Copy this prompt into Codex

Sign into the new host’s accounts, open a local Codex task and copy the entire block below. The repository must remain private. Paid collection and Amazon stay paused.

Use the copy button on this block, or [download the identical plain-text prompt](docs/handover/CODEX_SETUP_PROMPT.txt). See the [full walkthrough](docs/handover/NEW_HOST.md) for the detailed restoration steps.

```text
Set up a complete, independently hosted copy of the Kidde Intelligence Hub under my accounts.

Source repository:
https://github.com/Alex-Cunningham/Kidde-intelligence-hub-

Backup release:
https://github.com/Alex-Cunningham/Kidde-intelligence-hub-/releases/tag/host-copy-2026-12-15

Keep paid collection and Amazon paused throughout. Do not purchase credits, renew allowances, reactivate billing, call paid providers or scrape Amazon.

1. Download and inspect the package

- Confirm I have authorized access to the private repository.
- Read START_HERE.md, AGENTS.md, docs/handover/NEW_HOST.md, assets.json and the included operating manual.
- Create a private repository under my GitHub account. Copy the source and all required branches, especially weekly-provider-state. Preserve its existing ledger, receipts and holds.
- Download archive-index.json and all 20 ZIP assets from the backup release. A clone or source ZIP alone is insufficient.
- Verify every archive’s size, SHA-256 and internal manifest using the included tools. Mirror all backup assets into a private release in my new repository.
- Extract into separate, new private folders. Never overwrite an existing production database or copy another person’s credentials.

2. Install and test locally

- Open the new checkout as the Codex project.
- Discover the three repository skills under .agents/skills and follow their instructions. Install them through supported controls if this Codex client requires it.
- Install the documented dependencies and run the doctor, offline tests and restoration rehearsal.
- Investigate failures and fix relevant packaging problems before continuing. Do not weaken authorization, validation or spending controls to make tests pass.

3. Deploy under my accounts

- Use my own permitted ChatGPT/Sites and Microsoft accounts. Discover available tools and workspaces before asking me for information.
- Create new private reporting and support Sites with new project IDs and empty databases. Do not deploy into the original owner’s Sites.
- Follow the documented new-host configuration and preparation tools. Replace original deployment targets and links with my verified destinations.
- Configure required secrets through supported secret stores. Never commit secrets or extract credentials from another account.
- Restore the sealed databases and report objects using the documented administrator restore pages. Verify exact counts, replay safety, access controls and downloads. Disable restore access after acceptance.
- Preserve historical ownership unless an old-to-new identity mapping has been independently verified. Do not expose everyone’s historical requests or reports to all users.

4. Restore the dashboard and reporting

- Publish the current report-and-model PBIX under my Microsoft account into a permitted workspace.
- Put the accepted dashboard source in restricted storage controlled by my account. Update its source mapping, reconnect credentials and configure scheduled refresh.
- Keep the 38,699-row accepted dashboard release separate from the earlier 35,465-observation hosted reporting release. Do not silently substitute or combine them.
- Connect the new reporting Site’s plugin through supported ChatGPT controls. Verify its installation link, reporting status, dated preview and PDF/CSV export.
- Check all six dashboard pages, filters, drill navigation, release totals and rating sums. Complete and inspect an actual refresh.

5. Reconnect support and workflow controls

- Keep support event driven through its webhook; do not introduce periodic model polling.
- Set up a permitted persistent runner under my account where required. Do not assume a closed Codex chat or someone else’s subscription supplies an always-on worker.
- Reconcile durable event history, uncertain jobs and notification receipts before switching consumers. Never run duplicate consumers or replay historical work automatically.
- Verify a harmless support request end to end. Ask for the test recipient and explicit approval before sending a test email; retain its actual delivery receipt.
- Keep paid_collection_paused and amazon_paused true. Do not reset the budget ledger. Run non-spending workflow checks, and distinguish expected collection blocks from successful live acquisition.

6. Complete the handoff

- Update the operating manual and asset register with my new links, setup steps, verified results and remaining limitations. Preserve its formatting, screenshots and clickable navigation.
- Commit relevant changes to my private repository and verify its automated checks.
- Keep the original services intact until replacement acceptance is recorded.
- Continue through all available setup and verification work. Ask only for genuinely required sign-ins, permissions, destination choices or missing information.
- Never claim a deployment, refresh, email or unattended pipeline works without direct evidence. If something cannot be completed, identify the exact blocker and required action.

Finish with my new repository, dashboard, reporting site, support site, plugin installation and SOP links, plus a concise checklist of what passed and what remains blocked.
```
