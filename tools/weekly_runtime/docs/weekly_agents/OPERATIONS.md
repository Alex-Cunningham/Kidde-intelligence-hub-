# Weekly autonomous collection V1 operations

For the first supervised delta, use [SUPERVISED_DELTA.md](SUPERVISED_DELTA.md). The `weekly_delta_supervised` workflow mode forces SELECT-only preflight and retains an approval-closed handoff.

## Schedule state

Autonomous Monday execution is disabled. `.github/workflows/weekly-intelligence.yml` exposes only `workflow_dispatch`, and `config/weekly.yaml` records `schedule.enabled: false`. Do not add the Monday cron until the manual three-source cloud smoke satisfies the promotion rule.

The intended future slot remains `12:15 UTC` every Monday—7:15 a.m. Central during daylight saving time and 6:15 a.m. Central during standard time. GitHub cron is UTC and does not follow daylight-saving changes.

## Manual run

In GitHub, open **Actions -> Weekly Kidde Intelligence -> Run workflow**. Select `source_smoke`. The `source` and `runner_class` controls are explicit; `configured` applies the reviewed routing in `config/weekly_smoke.yaml`. Smoke mode receives no Azure, Power BI, retailer, or AI credentials.

The governed default is hybrid: Walmart uses a fresh GitHub-hosted Ubuntu runner, while Home Depot and Lowe's use the TruePoint-owned persistent-browser runner labels `[self-hosted, kidde-browser]`. "Persistent" describes the maintained host, not browser state: every invocation launches a fresh Playwright browser context with no reused profile, cookies, local storage, or personal session. Both classes execute the same script, manifests, parsers, evidence contract, bounded retry rule, and artifact upload.

Use these supervised smoke controls:

| Test | mode | source | runner_class | Expected host |
|---|---|---|---|---|
| Walmart Smoke #2 | `source_smoke` | `walmart_us` | `configured` | GitHub-hosted |
| Home Depot persistent smoke | `source_smoke` | `home_depot_us` | `configured` | `[self-hosted, kidde-browser]` |
| Lowe's persistent smoke | `source_smoke` | `lowes_us` | `configured` | `[self-hosted, kidde-browser]` |

The runner-class override exists for supervised diagnosis. It does not change the target manifest, parser, retry behavior, or artifact contract. Do not report a source outcome until the corresponding Actions job and uploaded evidence exist.

Select `weekly_collection` only after the smoke promotion rule passes. For that mode, leave `source=all` for the normal run, use a stable `run_id` for a supervised retry, and optionally supply a prior Actions run ID in `resume_run_id`.

Locally, from the repository root:

```bash
.venv/bin/python scripts/run_weekly_intelligence.py --run-id 2026-W39-supervised-01
```

Use `--source walmart_us` to isolate one source. Use `--select-preflight` only when the approved read-only Azure environment is configured. That flag does not enable writes. A collection-only run returns `PASS_WITH_EXCEPTIONS` because its SELECT-only preflight and approval package are intentionally incomplete.

## Inspect and retry

Download `weekly-intelligence-artifacts`. Start with `weekly_run_report.md`, then `qa_report.json`, `state.json`, and the cited source artifact. `BLOCKED` means a QA NO-GO. `PASS_WITH_EXCEPTIONS` means partial completion or human review. Fix the underlying input or layout issue, then manually retry with the prior artifact and stable run ID. The checkpoint validates evidence hashes before reuse.

Artifacts are retained for 30 days. Collection artifacts are uploaded even when a source or final status fails. Do not place `.env`, cookies, browser profiles, credentials, API keys, or passwords in the artifact tree.

An access or parser failure retains only safe diagnostics: sanitized final URL, HTTP status, page title, expected selector/payload presence, rendered challenge evidence, UTC timestamp, a script-free/form-value-free DOM snapshot, and a screenshot when the browser permits it. Never add cookies, storage state, request headers, tokens, credentials, or a browser profile to diagnostics.

## Source and model controls

Edit `config/weekly.yaml` in a reviewed pull request. Set a source's `enabled` field to `false` to disable it. Adjust hard limits conservatively. Model names are changed only under `model`; collector business logic contains no model names. AI remains unused while deterministic extraction succeeds.

Agent-Reach is disabled. Enabling the flag without a pinned reviewed version is rejected, and the current adapter intentionally stops until a separately approved integration exists.

## Persistent runner operating requirements

TruePoint owns, patches, and monitors the provider-neutral Cloud PC, VM, or browser host. Register the GitHub Actions service with both `self-hosted` and `kidde-browser` labels, restrict its runner group to this repository, and make it available only for the supervised weekly window. A practical baseline is one concurrent browser worker, 2 vCPU, 4 GB RAM, 10 GB free disk, Python 3.12, and outbound HTTPS to GitHub, Python package infrastructure, and the governed retailer hosts.

Run the service under a dedicated non-personal account. Do not install or expose Alex's profile, any personal browser profile, retailer credentials, Azure production-write credentials, Power BI credentials, or interactive desktop state. Clear the Actions work directory and Playwright caches according to TruePoint retention policy after artifacts upload; retain only GitHub-hosted workflow artifacts. Apply OS/browser security updates, monitor runner availability, and remove the runner registration if ownership changes.

Provisioning readiness can be checked without touching a retailer by confirming the labels, repository restriction, service account, supported Python/runtime, outbound allowlist, and absence of prohibited credentials. Actual Home Depot and Lowe's readiness remains unproven until their separate supervised jobs complete with retained artifacts.

## Approval boundary

The run stops after collection, QA, transformation, and optional SELECT-only preflight. Generated review/V2 authorization locks remain `approved=false`. A human must review hashes, counts, exceptions, and the exact generated gated command. This workflow never runs that command, sets `ALLOW_AZURE_SQL_WRITES=true`, changes Power BI, or flips an approval.

Notification events have a modular bus but no configured sinks. Teams, monday.com, and email are future integrations and do not block collection.

## Cloud smoke promotion rule

Walmart and Home Depot must both be GREEN. Lowe's may be GREEN or a bounded YELLOW that cannot imply false completeness. Lowe's RED keeps it disabled from any later scheduled collection. Every source retains `collection_report.json`, `checkpoint.json`, `raw_evidence/`, `qa_report.json`, and `smoke_result.json`, including on failure. Scheduling remains disabled regardless of a smoke result until a separate reviewed change explicitly enables it.
