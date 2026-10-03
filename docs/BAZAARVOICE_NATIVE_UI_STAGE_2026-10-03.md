# Separate native-UI evidence stage

The first native-UI pilot page passes bounded acquisition checks: 25 cards, 25 unique Review IDs, agreeing detail-link IDs, discrete 1–5 ratings, valid displayed dates, captured visible review text, no unexpanded Show more controls, and exact snapshot/card Review ID order. The UI advertises **Reviews are filtered by submission date.** Its declared population is 4,450 reviews across 178 pages, under the requested January 1, 2024–October 3, 2026 filter. These checks support preserving the already authorized visible evidence; they do not approve date equivalence or completeness.

## Date and identity limits

Pilot overlap with sealed native CSVs finds 17 shared Review IDs. All 17 ratings agree. Fifteen displayed UI Posted dates equal CSV submission dates; two are one calendar day earlier. Exact per-review timestamp comparisons remain in the sealed local summary, not the safe report. A timezone display shift is possible but unproved. No correction is applied. Additional pages can expose more discrepancies.

Every UI record retains its displayed Posted date/label, advertised submission filter, full raw page evidence, capture UTC timestamp, stable Review ID and native detail link. `review_submitted_at`, `review_published_at`, source timezone and first moderation remain null. Every record is explicitly quarantined for submission-date analytics. Raw UI evidence is retained; quarantine does not discard the source observation or its rating.

Product names are display labels only. `source_product_id` remains null and every row is unmapped; no name join or canonical approval is inferred. CSV and UI corpora remain separate even when Review IDs match. Do not add their volumes together as unique reviews.

## Executable adapter

- `src/processing/bazaarvoice_staging/ui_stage.py`: parse, immutable stage, seal verification, explicit UI-date serving, safe CSV-overlap comparison.
- `scripts/stage_bazaarvoice_ui.py`: stage a consecutive captured prefix or the completed capture to a fresh local run.
- `tests/test_bazaarvoice_ui_stage.py`: ten focused tests.
- `exports/bazaarvoice_native_ui_pilot_2026-10-03.json`: safe pilot summary only.
- Local-only pilot: `data/raw/bazaarvoice_native_ui/pilot_2026-10-03-v2/`. Raw pages and `staged_ui.jsonl` contain review text and potentially personal information. **Never commit them.**

The stage requires consistent requested scope and declared totals, consecutive pages starting at 1, correct 25-card ranges (or the exact last-page remainder), matching numbered source routes, unique Review IDs across pages, correct native detail links, valid discrete ratings and complete displayed-date labels. It fails closed on missing/repeated pages, changing totals, ID duplicates, card-count errors, snapshot/card ID-order disagreement, invalid dates/ratings or remaining Show more buttons. It preserves genuinely missing/blank text and title; missing text is counted explicitly. A body, when present, must appear in its visible card text. Exact whole-card substring matching against accessibility snapshots is inappropriate because their layout differs.

Each run copies raw page bytes, verifies their SHA-256 values, records per-page scope/range/capture timestamps and hashes, writes staged UI records and a safe summary, and seals its manifest plus outputs. Existing runs cannot be overwritten. Capture UTC minimum/maximum and any displayed dates outside the requested submission-filter window remain explicit. Captured pages represent a traversal over time, not an atomic server snapshot.

Once all pages are available, run the CLI with `--pages-root`, a fresh `--output-root` and `--run-id`, each separately verified native `--csv-run`, and `--safe-report`. `--through-page 1` selects the pilot only. Without that option all captured page files are checked; a gap causes rejection rather than omission. Do not stage while a page file is still being written.

`serve_ui(run)` returns local sensitive rows. Filtering by dates requires the explicit `date_basis='ui_displayed_posted_date'`; submission/publication date requests are rejected. Review-ID drillthrough uses `review_id=...`; records retain page hash, page number and card ordinal. Source and output seals are rechecked before serving. No database or browser operation is performed by this adapter.

## Acceptance limits

When all 178 consecutive pages and 4,450 unique IDs are validated, `declared_ui_population_fully_captured` can become true. `client_or_historical_completeness_proven` remains false. Submission-date analytical quarantine and unresolved Product IDs remain explicit for the entire UI corpus. Ten UI tests plus the prior 24 Bazaarvoice tests pass (34 total), including safe-export removal of row-level date exception values. Independent QA confirmed the captured-page pilot and recommended the now-implemented exact snapshot/card identity sequence check.

This task makes no report requests, sends no messages, changes no Azure or Power BI assets, approves no identities, and never merges the CSV and UI populations.


## Full capture acceptance

The completed immutable run is `data/raw/bazaarvoice_native_ui/full_2026-10-03/`. All **178 consecutive pages** validate against the same visible total; **4,450 globally unique Review IDs** match the declared UI population exactly. No body text is absent. Raw capture observations span **2026-10-03 05:34:23.490 UTC–05:51:22.999 UTC**. The auxiliary filter-panel snapshot at 05:50:59.233 UTC verifies the January 1, 2024 and October 3, 2026 control values and the submission-date filter statement; it is sealed separately and does not count as a page.

The safe aggregate report is `exports/bazaarvoice_native_ui_full_2026-10-03.json`. The safe metadata-only manifest copy is `exports/bazaarvoice_native_ui_manifest_2026-10-03.json`; it has the same SHA-256 as the local sealed manifest: `f224cc28e9ce1f30cd5c49f4cb6f9786671e19420b706e90582b19c887fc1334`. The auxiliary evidence hash is `752f9bc7dd0a2e19e040fa8c73502d8f868222b3bf33217330fc995d815ab30f`. Raw page JSON, reviewer text, IDs, and staged rows remain local only.

Observed star counts (1 through 5) are **2,309 / 159 / 106 / 225 / 1,651**, totaling 4,450; source-observed average rating is **2.719101**. Displayed Posted dates span January 23, 2024–September 30, 2026; none fall outside the requested window. This is a UI-filtered evidence cohort, not an approved client historical population.

All **22** IDs from the retained native CSV samples occur in the full UI corpus. Ratings agree for all 22; displayed dates agree for 17 and differ for five. No identity is merged across corpora. All **4,450** UI submission dates remain analytically quarantined and all **4,450** Product IDs remain unmapped. Source-product labels never become approved joins.

Full serving verified the stage seal and returned 4,450 distinct rows with submitted/published dates and Product IDs null. A submission-date filter request was rejected; explicitly labeled UI displayed-date queries worked. As diagnostics only, the displayed-date August window contains 19 UI observations, and the displayed-date pre-September-2024 window contains 1,355. These are not submission-date, publication-date, or client benchmark results.

`declared_ui_population_fully_captured: true` refers exclusively to this observed screen traversal. `client_or_historical_completeness_proven: false` remains unchanged. Further date/timezone evidence and source-product mapping are still required before approved analytical or canonical use.
