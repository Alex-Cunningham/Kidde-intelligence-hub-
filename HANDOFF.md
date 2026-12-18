Please set up an independently hosted copy of the Kidde Intelligence Hub.

**Repository:**  
https://github.com/Alex-Cunningham/Kidde-intelligence-hub-

The repository is private, so your GitHub account needs access before starting.

**Sign into these accounts:**

- **GitHub:** Your own account, with access to the source repository and permission to create a private repository.
- **ChatGPT/Codex desktop:** Your own account with access to the required Codex and Sites tools.
- **Microsoft:** Your work account with permission to use Power BI and SharePoint.
- **Azure:** Your own approved subscription and permissions to create/configure Azure SQL. Administrator assistance may be needed.
- **Work mailbox:** Needed later to enable and verify support-request email updates.

**Setup instructions:**

1. Open Codex desktop and clone the repository into a local task.
2. Open the exact setup prompt here:  
   https://github.com/Alex-Cunningham/Kidde-intelligence-hub-/blob/main/CODEX_SETUP_PROMPT.md
3. Copy the **entire prompt** into that Codex task and let it work through setup and verification.
4. Follow any required sign-in or administrator steps using your own accounts. Do not copy the original owner’s credentials.
5. Make sure Codex downloads and verifies **all 20 core backup ZIPs plus the additional Azure SQL ZIP**, along with the current prompt, SOP and checksum indexes. A repository clone alone does not include the databases.
6. Have Codex restore Azure SQL into a **new empty database**, deploy new private reporting/support sites, publish the Power BI copy and reconnect its SharePoint source.
7. Require actual verification of database restoration, reports, permissions, dashboard refresh and support delivery before retiring the original system.

The operating manual is in `docs/operating_manual/`. Start with `START_HERE.md` and follow the linked handoff walkthrough.

**Keep paid collection and Amazon paused.** Do not purchase credits, renew allowances, reset the provider ledger or enable collection. Preserve the `weekly-provider-state` branch.

The clean-download rehearsal passed. Your own Microsoft/Sites deployment and Azure identity setup still need live verification. Record anything blocked instead of marking it complete.
