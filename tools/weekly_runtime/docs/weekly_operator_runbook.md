# Kidde Intelligence Hub weekly operator runbook

## 1. Lock the run

Copy `data/templates/weekly_run_spec.json`, assign a unique ISO-week run ID, and replace each placeholder with that week's governed exact-target manifest, capture root, limits, and established source commands. Do not reuse old target manifests merely to fill a quota.

Start or resume with:

```bash
.venv/bin/python scripts/weekly_orchestrator.py start --spec data/manual/weekly_<RUN_ID>.json
.venv/bin/python scripts/weekly_orchestrator.py bind-processors --state data/weekly_runs/<RUN_ID>/state.json
```

The command creates `state.json`, `summary.md`, an immutable spec copy, and one exact Work prompt per source. Repeating it with the identical spec reuses state without restarting completed work.

## 2. Run browser tasks in Work

For a supervised one-target Browser Capture Resume, use [the partial target procedure](weekly_agents/PARTIAL_TARGET_RESUME.md). It records target QA and source progress while preserving the full-source gate below.

Open each file in `data/weekly_runs/<RUN_ID>/browser_tasks/` and paste it into ChatGPT Work. Work must return the collection report and checkpoint paths. Record them:

```bash
.venv/bin/python scripts/weekly_orchestrator.py record-browser \
  --state data/weekly_runs/<RUN_ID>/state.json \
  --source <SOURCE_KEY> --report <REPORT_JSON> --checkpoint <CHECKPOINT_JSON>
```

Partial browser completion stays `waiting_human`; resume the same prompt and checkpoint. Completed pages must be hash-reused with zero refetches. CAPTCHA, verification, access denial, identity drift, or exceeded limits block only that source.

## 3. Resume deterministic work

The bound weekly processor performs evidence verification, immutable import, source-adapter parsing, governed transformation, identity resolution, overlap planning, and offline V2 analysis in one restartable command:

```bash
.venv/bin/python scripts/weekly_orchestrator.py process-source --state <STATE> --source <SOURCE>
```

The command writes no Azure data. It registers the governed batch, transformation report, intelligence output, and hashes, then makes `review_preflight` ready. Invoke the bound source-neutral SELECT-only preflight with:

```bash
.venv/bin/python scripts/weekly_orchestrator.py preflight-source --state <STATE> --source <SOURCE>
```

This generates the exact unapproved review authorization payload and command. Alex approves the generated payload; the operator does not reconstruct a command from historical wave notes.

After an approved review commit and postflight, register the live-ID V2 SELECT-only result and serialized persistence manifest with:

```bash
.venv/bin/python scripts/weekly_orchestrator.py register-v2-preflight \
  --state <STATE> --source <SOURCE> --result <V2_SELECT_ONLY_REPORT>
```

The generated V2 lock points to `scripts/persist_weekly_v2.py`. That writer rechecks the live plan against the approved entity counts and manifest hash immediately before one atomic V2 transaction.

Stages advance only in order. A source failure does not mutate or roll back another source; continue safe deterministic work for unaffected sources.

## 4. Obtain separate write approvals

Stop after each SELECT-only preflight. Once governance separately approves the exact scope, record the immutable lock:

```bash
.venv/bin/python scripts/weekly_orchestrator.py authorize-stage --state <STATE> \
  --source <SOURCE> --stage review_persistence --authorization-lock <LOCK_JSON>
```

Then execute the already-approved command with both write gates. Repeat separately for V2. Never combine the two approvals.

## 5. Recovery

- Partial browser run: retain evidence and checkpoint; rerun Work with the same prompt. Never delete or rewrite captured files.
- Failed preflight: do not write. Resolve the named evidence, identity, schema, or live-state conflict; rerun SELECT-only and attach the new report.
- Failed persistence: the existing service rolls back the whole transaction. Confirm rollback SELECT-only, leave the stage failed, repair the cause, obtain renewed authorization if the plan/hash changed, then rerun.
- Process interruption: restart from `state.json`. Completed stages and matching artifacts are reused.
- Transient error: operator may retry from the last checkpoint. CAPTCHA/access/authentication failures are never auto-retried.

Retryable exceptions are resumed explicitly—never automatically—with:

```bash
.venv/bin/python scripts/weekly_orchestrator.py retry-stage --state <STATE> --source <SOURCE> --stage <STAGE>
```

The default policy permits three deliberate attempts with recorded 60/300/900-second guidance. The orchestrator does not sleep, bypass controls, or invoke a retry on its own.

## 6. Power BI handoff

Refresh is permitted only after all source postflights are complete, the identical-rerun checks show zero creates and conflicts, V1/V2 validation passes, all 17 V2 serving views have zero duplicate grains, freshness is within policy, and no exception remains unresolved. Record that result as `power_bi_readiness`; the summary will display `READY`.

Generate, but do not execute, the consolidated refresh handoff with:

```bash
.venv/bin/python scripts/weekly_orchestrator.py power-bi-handoff --state <STATE>
```

It emits machine-readable `power_bi_handoff.json` and human-readable `power_bi_handoff.md`.

## Human-time budget

Typical weekly touch time is 2–3 hours: 20–30 minutes to approve targets/start, 60–90 minutes supervising Work across three sources, 20–30 minutes reviewing identity/preflight exceptions, and 20–30 minutes for the two separately gated persistence decisions and refresh handoff. Browser runtime and deterministic compute can continue without active supervision.
