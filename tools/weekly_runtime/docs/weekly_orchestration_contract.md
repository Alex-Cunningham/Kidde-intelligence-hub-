# Weekly orchestration contract

The weekly layer coordinates the proven source workflows; it does not replace collectors, governed review contracts, persistence services, or V2 intelligence.

## Durable run state

`data/weekly_runs/<run_id>/state.json` is the machine-readable authority. Writes use atomic file replacement. Starting the same `run_id` with the same spec reuses the existing state; a changed spec fails closed.

Each source contains its locked target-manifest path and SHA-256, exact target identities, browser limits, capture root, stage state, artifacts and hashes, metrics, and exception references. The run also retains an append-only event log, global serving/readiness stages, freshness threshold, and unresolved exceptions.

`processing_contracts/<source_key>.json` is the run-specific Work/processor boundary. It fixes the report, checkpoint, active raw-evidence root, governed import root, batch/report/intelligence/preflight outputs, adapter/parser version, synthetic namespace, capture limits, and prior-production review baseline. The contract has both a file SHA-256 and a canonical governed SHA-256. Historical Wave 1/Wave 3 commands remain valid because the contract is an optional processor input; weekly execution supplies it explicitly.

Stage statuses are `pending`, `ready`, `waiting_human`, `waiting_approval`, `running`, `completed`, `failed`, `blocked`, or `skipped`. Completed immutable browser work cannot be replaced by a different report/checkpoint pair.

Target-scoped Browser Capture Resume adds a separate `partial_resume` progress record under each source. Its states are `BROWSER_CAPTURE_REQUIRED`, `PARTIAL_EVIDENCE_RECEIVED`, `PARTIAL_QA_PASSED`, `SOURCE_PARTIALLY_COMPLETE`, and `SOURCE_COMPLETE`. A target-level GO keeps the browser stage at `waiting_human` while other targets remain. See [the target resume contract](weekly_agents/PARTIAL_TARGET_RESUME.md).

## Source stages

| Stage | Mode | Required outcome |
|---|---|---|
| target_preparation | deterministic | Locked exact-target manifest, target count, file hash |
| browser_collection | human/Work | Immutable raw evidence, report, checkpoint, hashes |
| evidence_import | deterministic | Repo evidence copy with original bytes and lineage preserved |
| review_transformation | deterministic | Governed review batch and reconciliation report |
| identity_resolution | deterministic plus governed exceptions | Exact/ambiguous/rejected dispositions without fuzzy authority |
| review_preflight | SELECT-only | Creates/reuses/conflicts, lineage, identity and atomicity checks |
| review_persistence | approval-gated | One atomic review/evidence transaction |
| live_id_v2_rebuild | deterministic plus SELECT-only IDs | Intelligence package rebuilt with persisted review IDs |
| v2_preflight | SELECT-only | Exact entity plan, hash, evidence lineage and conflict checks |
| v2_persistence | approval-gated | One atomic V2 transaction |
| postflight_idempotency | SELECT-only | Counts, lineage, serving compatibility, zero-create rerun |

Global stages are serving validation, Power BI readiness, and the run summary. Power BI readiness requires every source postflight, V1 and V2 PASS, all 17 V2 view grains at zero duplicates, no unresolved exception, immutable refresh inputs, and freshness within the configured threshold.

## Metrics

The common state supports targets attempted/completed/blocked, pages captured/reused, raw/governed/eligible reviews, duplicate counts, exact/ambiguous/rejected mappings, review and V2 creates/reuses/conflicts, serving checks, freshness, and human exceptions. Source reports remain the detailed authority; the orchestrator stores their hashes and common rollups.

Weekly overlap has six explicit outcomes: existing review reuse, new destination evidence on a reused review, genuinely new review, material conflict, pooled/syndicated destination observation, and governed synthetic reuse/collision. Destination evidence remains in the immutable batch even when the review fact is reused. Only genuinely new, exact reviews enter that week's offline intelligence population.

## Work handoff envelope

Every collection report and checkpoint repeats `run_id`, `source_key`, `batch_key`, target-manifest file/content hashes, and the source evidence-schema version. The report separates `evidence_files` from `audit_only_evidence`, includes totals within the contract limits, and contains `restart_verification.validation_passed=true` with `duplicate_refetches=0`. Registration verifies target ownership, file location, SHA-256, manifest lineage, limits, and restart behavior before the source processor can run.

## Exceptions and retry policy

Transient network failures, service timeouts, and explicit rate limits are retryable up to the operator-defined source policy. The orchestrator never sleeps and retries blindly: it records the exception and requires a deliberate resume from the last durable checkpoint.

CAPTCHA, human verification, authentication, access denial, hash mismatch, schema drift, identity/natural-key conflicts, lineage failures, orphan records, scope violations, and missing approval are non-retryable. They require correction or governance review. Rate limiting never authorizes bypassing the retailer restriction.

## Write authorization

Review and V2 persistence stages require all of the following:

1. Every earlier stage completed.
2. An immutable authorization-lock file recorded into state by SHA-256.
3. The same lock supplied at execution.
4. An explicit source command containing `--write-db` or `--persist-v2`.
5. `ALLOW_AZURE_SQL_WRITES=true` in the operator environment.

No other stage may contain a write flag. Azure failures remain the responsibility of the existing atomic persistence service; the orchestrator records the failed attempt and does not advance.
