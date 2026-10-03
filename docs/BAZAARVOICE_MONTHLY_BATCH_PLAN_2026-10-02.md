# Bazaarvoice monthly historical batch plan

CODEX-BV-002 delivers an offline plan, not export authorization or completed historical coverage. User-local cutoff is **October 2, 2026, America/Chicago**. The deterministic manifest contains **34 months × 2 separate channels = 68 batches**, January 2024 through October 2026. October ends before source-displayed October 3 and is explicitly a partial calendar month. Source timezones remain unverified; no conversion to Chicago time is inferred.

## Verified local evidence and remaining gaps

The existing immutable native-August run verifies successfully: 18 accepted distinct native identities, zero quarantined rows, and a 567-row catalog. The native CSV SHA-256 is `29b4e72fc42b022f1fd07587ea1455e179735f8b87429aa6da5b9939ffe0a314`; catalog SHA-256 is `2762e963b036941b4ab00cb9a6c792b815c420b44349c6208c4a8ed524fd2bf8`. A second immutable native run stages the September 21–27 source file under `native_september_21_27_2026_20261003`: **3 accepted distinct identities**, zero quarantine, and three exact Product ID joins to the same 567-row catalog. The source file SHA-256 is `76a3bb4c96c0aa94a92bbca1531faa74d976773873ea034c54f07fe144aff857`; the sealed manifest SHA-256 is `bfde2e6f1bfd71c3fe46a9351362b8d8e6a5df78fc3e71e9e41ff18464660bd2`. Its observed submission dates span September 21–25. The [acquisition sidecar](../exports/bazaarvoice_native_september_acquisition_2026-10-02.json) records report ID 274789 as reported from the native UI, the requested September 21–27 window, and unknown report-filter date basis, timezone, and original download time. Both runs support **two partially observed batches and zero proven complete batches**. They do not prove historical SKU eligibility, posted-date semantics, or completeness for either month.

The remaining **66 batch/channel combinations are unavailable in the inspected local sealed-run inventory**. Counts are null, not zero. This describes local evidence, not a claim that the provider has no reviews. Known network report IDs 274797–274800 belong to the separate Work acquisition task; this planner does not infer their month scope, completion, filenames, or availability. They are not assigned to monthly batches without delivered evidence. No reports were created, submitted, retried, or downloaded by this task.

This offline planner does not assess acquisition readiness or grant export authorization. Source readiness decisions belong in `data/manual/current_state.json` and may change independently of this evidence inventory. Native has two successful small offline samples; network has no verified supplied CSV here. The supervisor independently assessed native as `READY_WITH_CONDITIONS` for a controlled pilot, but the intended recipient still requires explicit approval: automatic approval review rejected Run report, so it was not executed. This plan cannot waive that gate or authorize a historical launch. Monthly export reliability and complete requested scope remain unproven in this inventory.

## Reproduce the manifest

```sh
.venv/bin/python scripts/plan_bazaarvoice_history.py \
  --as-of 2026-10-02 \
  --runs-root data/raw/bazaarvoice_historical \
  --output exports/bazaarvoice_monthly_batch_plan_2026-10-02.json
.venv/bin/python -m unittest discover -s tests -p 'test_bazaarvoice_hist*.py'
```

The planner uses the existing `stage.verify` contract and never modifies a sealed run. It emits file names, SHA-256 hashes, headers, counts, resume states, and monthly coverage metadata only. No raw review IDs, review text, reviewer fields, or absolute local evidence paths are emitted. Each batch hash is SHA-256 of its sorted, indented UTF-8 JSON with a final newline, excluding its own `batch_manifest_sha256` field. Identical inputs and cutoff produce identical bytes. Seal the whole output hash in the handoff.

## Monthly acquisition and validation contract

Each batch is a source channel plus half-open submission-date interval. Native and network stay separate. Acquisition metadata must eventually include provider report ID, exact requested filters, date field and timezone, eligible roster/version, destination scope, export creation/completion times, filename and bytes/hash, downloaded time, headers, raw row count, expected chunks/pages, and documented truncation/completeness status. Unknown fields stay unknown. Blank expected-file lists in this plan mean names are unknown, not that zero files are expected.

Before stage, verify file bytes and exact scope. Retain original CSVs in governed local storage. Invoke the existing staging CLI with the actual files and catalog, using a new run ID for every acquisition attempt. Native requires exact catalog Product ID matches; network Product IDs remain destination identifiers and must not join directly to native catalog or V2 models. Retain inactive/historical catalog products. Review identity is source kind × destination instance × Review ID; the same ID in different destinations remains distinct source observations, with syndication origin unresolved.

For every month, require these checks before a later operator can call it complete:

1. All requested chunks present; provider filters and source submission-date semantics match the interval. A zero-row export is meaningful only with independent proof of requested scope and successful complete export.
2. Stable Review ID, required Product ID, valid submission date, valid rating, and network destination. Missing values quarantine. Preserve submission, moderation, publication when available, and collection separately; never substitute moderation or collection for submission.
3. Raw rows equal staged plus quarantined within each stage run; distinguish row count from distinct identities. Quantify out-of-window rows and rows with unassignable dates before monthly inclusion. The planner counts only accepted dates within its cutoff and records excluded observations before the historical start and after the cutoff, both per run and in the summary. These exclusion counts count observations, not distinct reviews. It does not hide quarantine, whose run-level counts remain in source metadata.
4. Compare repeated captures/chunks using the same identity grain and record hash. Exact repeats count once across runs; changed records trigger `HOLD_IDENTITY_CONFLICT` globally in this conservative plan. Conflict checks compare all supplied verified staged observations before the date filter, including changed dates outside the historical window. Monthly distinct counts use only in-window identities independently of run ordering. If conflicting dates place an identity in two months, both monthly counts remain provisional under the global hold; do not sum them as unique corpus reviews. No conflict winner is approved.
5. Rating buckets total rated distinct observations; average rating has the same denominator; no join multiplication; raw lineage and future drillthrough survive. These are acceptance requirements, not claimed validations performed by this planning task.
6. Source/destination coverage, eligible product roster, date semantics, and identity exceptions are independently reviewed. Client August reconciliation remains FAIL with incomplete source coverage; matching a numerical count would not approve it. The legacy stage's `august_reconciliation.json` is August-specific and must not be represented as a monthly report for other periods.

## Retry and resume decisions

| Observed local state | Deterministic decision | Required next action |
| --- | --- | --- |
| No run directory | `AWAIT_INPUTS_NEW_RUN_ONLY` | Await legitimate source files; never submit a report automatically. |
| Valid immutable run and matching raw/output seals | `REUSE_VERIFIED_SEAL` | Reuse as evidence; verify scope separately; do not re-stage or append. |
| Mismatched manifest/raw/output hash | `HOLD_INTEGRITY_FAILURE` | Preserve evidence; investigate independently. Do not count it or repair it in place. |
| Incomplete/invalid run | `HOLD_INCOMPLETE_OR_INVALID_RUN` | Preserve failed attempt; use a fresh run ID only after input validation. |
| Missing monthly file/chunk | `AWAIT_SOURCE_FILE` | Keep the month/channel visibly unavailable and count null. |
| Partial observed month | `AWAIT_COVERAGE_PROOF` | Obtain documented export scope/completeness; do not silently promote. |

The existing stage removes its own newly created directory when a controlled staging exception occurs. A process crash can still leave an incomplete directory; the planner holds it. A later retry uses a new immutable attempt/run ID, stores the previous attempt reference and failure reason in the acquisition handoff, and revalidates all original file hashes. A new download with changed bytes must become a distinct attempt. Do not overwrite seals, append to old runs, or equate file hash with full-month completeness.

## Validation performed

Ten focused offline tests pass: two pre-existing staging tests plus eight planner tests. They cover immutable runs, native/network grain, submission versus moderation, missing identities, conflicts, required local cutoff, leap-year monthly boundaries, null absent counts, deterministic per-batch hashes, metadata-only output, exact duplicate detection across resumed runs, global conflict holds, exclusion of tampered/incomplete runs, and cross-boundary identity conflicts in both run orderings (before-start and after-cutoff dates). They do not prove provider export completeness, licensed coverage, or client semantics.

No Azure connection, production persistence, taxonomy approval, Power BI change, external message, or source report submission is part of this task. The acquisition/staging task CODEX-BV-003 remains separately blocked pending legitimate network files.
