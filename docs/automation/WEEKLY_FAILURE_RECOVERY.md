# Weekly provider job: diagnose a failed run

Open [Kidde prepaid provider capture](https://github.com/Alex-Cunningham/Kidde-intelligence-hub-/actions/workflows/kidde-provider-weekly.yml), choose the failed run, and read its job summary and `provider_run_report.json` artifact. A green engineering-test run proves code checks, not successful collection or publication.

For a fresh, non-spending diagnostic, select **Run workflow**, leave **collect** false, and choose the desired source. This reads the remote control state and reports its eligibility. It makes no provider requests, does not load provider credentials, reserves no credits, and changes no accepted data. An unresolved control deliberately fails this diagnostic.

## Diagnosis confirmed December 15, 2026

- **Current decision: paid collection stays blocked.** The user declined renewal of the unused prepaid reservation on December 15. `tools/provider_runtime/config/execution-policy.json` now enforces that decision before any provider client or paid request is created, including the Target sample route. Missing or invalid policy also stops collection. Amazon stays paused independently. Do not change this policy, extend the allocation, clear holds or run paid provider tests without new authorization.
- The schedule fired. Six provider jobs since November 16 were red; engineering checks passed.
- The first inspected failure, run `43887760300`, captured schema-valid Lowe's, Best Buy and Home Depot pages. Walmart remained on `LISTING_PROVENANCE_MISSING`; captured pages remained pending qualification, so the overall job failed deliberately. It was not a broken GitHub runner.
- On November 16 a separate API.SH Home Depot request returned HTTP 502, with zero reported credits. The persistent API.SH account hold is `PROVIDER_ACCESS_OR_TRANSPORT_FAILURE`. That hold currently blocks its Lowe's and Best Buy routes as well. The old Amazon endpoint refusal was already isolated separately; Amazon remains paused.
- `config/allocation.json` expires at **November 30, 2026, 00:00 UTC** (November 29, 6:00 p.m. Central). All current scheduled paid dispatches must stop. This is an authorization limit, not proof that a provider balance is empty.
- The remote allocation contains 40 reserved units per provider. The December 15 snapshot accounts for 14 API.SH and 13 Scavio reserved units. Arithmetic remainders of 26 and 27 do not authorize spending after expiration and are not a fresh provider-balance check.
- The previous catch-all error hid these controls behind `BLOCKED_CHECK_PRIVATE_CONTROL_STATE`. The client could also create a misleading local `inflight` marker before a dispatch was rejected. Dispatch preflight now occurs before client/session creation, and artifacts use fixed, secret-safe diagnostic codes.

## Recovery order

1. **Keep historical evidence.** Download the failed run's artifacts and preserve `provider-credit-state.json` from `weekly-provider-state`. Never rerun an unknown provider request or reset its reservation.
2. **Respect the current paid pause.** Renewal was declined; no paid recovery run is authorized. If the user later changes that decision, obtain an explicit replacement prepaid allowance and expiry and check current provider access and balance before preparing it. Bind it to a canonical reservation and a reconciled remote state. Changing allocation JSON alone will trigger `ESCROW_ALLOCATION_CHANGED`; editing a date is not a valid renewal. No renewal or billing change was performed by this repair.
3. **Resolve the exact account hold.** Review the retained November 16 HTTP-502 receipt and charge evidence. Record a bounded, authorized resolution before removing or narrowing the API.SH hold. Do not remove it merely because it is old. Do not clear the independent Amazon endpoint hold or resume Amazon.
4. **Qualify the captured sources.** Walmart needs verified listing provenance. The currently enabled three routes capture only one page per selected listing; the result remains observed-only until source identity, dates, text/rating-only semantics and duplicates pass qualification. Do not call a one-page pilot a complete weekly delta.
5. **Run the control check with collect=false.** Confirm it reports the intended eligible routes without state changes or spending. Any remaining source hold must remain visible; an all-source run includes the held Walmart target and will still be incomplete.
6. **Only then run an authorized bounded capture.** Confirm its receipt and raw evidence before qualifying/importing. Check `end-to-end-readiness.json` separately: accepted-data imports, SharePoint publication, reporting ingestion and dashboard acceptance remain distinct gates. This scheduled provider job does not write SQL or update Power BI.

## Diagnostic codes

| Code | Meaning / next check |
|---|---|
| `PAID_COLLECTION_PAUSED_BY_USER` | Collection was explicitly paused. Do not renew or dispatch without a new decision. |
| `EXECUTION_POLICY_UNVERIFIED` | The local authorization policy is missing or malformed. Stop; no permission is inferred. |
| `PREPAID_ALLOCATION_EXPIRED` | Obtain a newly authorized, reconciled allocation. Reruns cannot extend it. |
| `PERSISTED_SOURCE_HOLD` | Inspect the specific account/route hold in the private control state. |
| `PRIOR_PROVIDER_OUTCOME_UNKNOWN` | Reconcile the original request outcome; do not replay it. |
| `PREPAID_ESCROW_EXHAUSTED` | Reserved upper bounds reached the allocation, including uncertain calls. |
| `ESCROW_ALLOCATION_CHANGED` | Config digest and remote allocation differ. Do not reset the remote ledger to force a match. |
| `REMOTE_STATE_UNAVAILABLE_NO_DISPATCH` | Inspect repository/branch access; no permission is inferred from an API failure. |
| `UNCLASSIFIED_CONTROL_FAILURE` | Inspect privately; arbitrary exception strings are suppressed to avoid credential disclosure. |

The expiry, hold, no-replay, budget and compare-and-swap checks remain enforced at dispatch time. Neither a successful diagnostic nor a passing test is evidence that accepted reviews reached the dashboard.

## Publication work still required

Follow [the Microsoft setup walkthrough](MICROSOFT_ADMIN_SETUP.md) for the limited GitHub-to-SharePoint identity. The existing account's Power BI schedule does not give GitHub permission to deliver new data. No working publisher identity or reporting-service machine import is currently configured. Source qualification and durable release storage also remain open. These gaps must remain visible even while paid collection is paused.

The runtime configuration still names the original 35,465-row seed. Do not overwrite the current accepted file with that seed or initialize a publisher from it. Reconcile the live parent release and its retained acceptance evidence before any publication. The retained December 1 acceptance records 38,699 rows; the SharePoint file metadata inspected December 15 reports its last modification on December 1. Metadata alone is not a new byte-level or dashboard acceptance check.
