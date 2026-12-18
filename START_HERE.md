# Start here: Kidde team package

[Send these exact handoff instructions](HANDOFF.md) — repository, required sign-ins and the complete setup route.

Use this private repository as the shared source of code, callable Codex skills, site backups and the Word operating guide. The current sites and Power BI report still have account-bound ownership. This package prepares their transfer; it does not claim that transfer or unattended delivery is complete.

## Copy the exact setup prompt

[Open the complete copy-and-paste Codex prompt](CODEX_SETUP_PROMPT.md). It includes the repository and backup links, setup, restoration and verification steps, with paid collection and Amazon paused. The same prompt is in the Word SOP.

## Copy to the next host

Use the current `main` branch for installation code. The backup release’s automatic “Source code” ZIP is pinned to its historical tag; it does not include later setup fixes. Download the 20 sealed data ZIPs and index separately.

Follow [Copy the system to a new host](docs/handover/NEW_HOST.md). Download all 20 private release assets as well as the code; a clone or source ZIP omits the backup assets and service connections. New-account deployment and cutover are still required. Also download the [December 18 Azure SQL supplement](docs/handover/AZURE_SQL_RESTORE.md): the original 20 archives did not contain the live Azure SQL database. Its restored data is now verified; new-account SQL identity binding remains required.

## Open it in desktop Codex

1. Sign in to GitHub with your own authorized account. You need access to this private repository. Downloading a link does not grant access.
2. Ask Codex to clone `https://github.com/Alex-Cunningham/Kidde-intelligence-hub-` and open that checkout as the task folder. Use a local desktop task when Power BI browser actions are needed.
3. Paste this request:

> Read START_HERE.md and AGENTS.md in this checkout. Check the repository skills, run the local doctor and offline tests, and explain any missing account access. Keep paid collection and Amazon paused. Do not copy another person's credentials or change live data during installation.

4. With Python 3.12 or newer, Codex runs `python3 tools/team_handover/hub.py doctor` and `python3 tools/team_handover/hub.py test`. These need no provider keys, database or network. A successful local setup does not mean the live pipeline is ready.
5. Start a fresh turn in the repository if skills have not appeared. Repo-scoped skills live in `.agents/skills/`; they do not need a separate cloud-plugin installation. See [OpenAI's skill guide](https://learn.chatgpt.com/docs/build-skills) for the supported repository layout. If your client does not discover repository skills, ask its built-in skill installer to install the three exact folders from this repository. Do not overwrite an existing same-named skill without reviewing it.

## Call a skill

- `$kidde-review-collection`: diagnose collection, collect permitted evidence and prepare qualified imports. Paid calls remain blocked; Amazon stays paused.
- `$kidde-dashboard-maintenance`: investigate and implement a requested report/site fix, then verify the actual saved result.
- `$kidde-hub-reporting`: preview and export a dated report through an authenticated service or supplied sealed snapshot.

Example: “Use $kidde-dashboard-maintenance to investigate an unreadable retailer dropdown on Compare. Preserve data and permissions, save the fix, verify the filter, and update the SOP.”

## Open the system

- [Word operating guide](docs/operating_manual/Kidde_Intelligence_Hub_Operating_Manual.docx) — download the editable document from GitHub, or use the shared link in the asset register.
- [Team transfer walkthrough](docs/handover/TEAM_TRANSFER.md) — accounts, sites, data, credentials and cutover checks.
- [Exact asset register](docs/handover/assets.json) — links, IDs, source commits and transfer status.
- [Weekly failure recovery](docs/automation/WEEKLY_FAILURE_RECOVERY.md) — why jobs stop and what a non-spending diagnosis can check.
- [Microsoft setup](docs/automation/MICROSOFT_ADMIN_SETUP.md) — missing limited file-publisher identity.

Skills provide reusable operating instructions. They do not include a Codex subscription, provider credits, browser login, cloud plugin authorization, site databases or a persistent runner. Scheduled work cannot rely on a closed desktop chat. Keep cloud jobs in GitHub and the support listener on a permitted persistent runner; the latter remains event driven.

## Current acceptance boundary — December 15, 2026

PRs #1 and #2 repaired control diagnostics and enforce the explicit paid pause. Provider/release regression checks pass. Sources still need qualification, and machine publication/import connections remain incomplete. The local source configuration names an old seed; reconcile the current accepted SharePoint parent before any publisher bootstrap. Do not claim an up-to-date dashboard from a green engineering run.
