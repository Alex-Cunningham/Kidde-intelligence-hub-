# Walmart local review history slice

This is a separate, offline Walmart source view built from two retained governed batches. It makes no new collection or database write. It is not part of the Bazaarvoice corpus, and its rows must not be added to the production review count without source-native collision and population reconciliation.

| Saved source | Retained rows | Since 2024-01-01 | Source status |
| --- | ---: | ---: | --- |
| `walmart_review_validation_2026-08-28.json` | 80 | 80 | Bounded validation evidence; the saved validation performed no Azure write. |
| `walmart_production_wave1_2026-08-29.json` | 288 | 265 | The saved postflight records this batch as already ingested. |
| **Distinct Walmart-native observations** | **368** | **345** | Zero duplicate or conflicting native IDs between these two batches. |

The [manifest](../exports/walmart_local_history_2026-10-03.json) seals two queryable JSONL files: [all retained observations](../data/raw/walmart_local_history/2026-10-03/all_observations.jsonl) and the [January 2024 onward serving window](../data/raw/walmart_local_history/2026-10-03/serving_since_2024.jsonl). Each row contains a hashed source-native identity, date, rating, mapping state, batch row index and hashes, and raw-page reference and hash. It omits review text, reviewer names, and raw Review IDs. Source records remain in their original batch and page files. A reviewer can follow the batch path and zero-based row index to the original record, then verify the referenced page hash and exact raw review ID, `reviewSubmissionTime`, and rating. All 368 row-level drillthrough checks and all 38 unique raw-page hashes passed.

The full retained slice spans 2020-10-12 to 2026-08-24. The serving slice has 345 rated observations across 30 of the 34 months from January 2024 through October 3, 2026. January–February 2024 and September–October 2026 are unobserved in these batches, not proven zero; no month is certified complete. Serving rating buckets are 1 star 73, 2 star 13, 3 star 7, 4 star 29, and 5 star 223. Mapping states are 263 exact, 20 candidate, 40 pooled variant ambiguous, and 22 rejected cross-variant. All 345 remain review observations; a mapping state never removes or reassigns a raw review. Source `reviewSubmissionTime` was checked as its displayed calendar date; timezone and client benchmark equivalence remain unverified. Syndicated destination observations retain their Walmart-native identity; no cross-source origin collapse was inferred.

Within this local serving slice, January–August 2024 has **20 observed rows**, average rating **4.75**, and star buckets **0/0/1/3/16** from one through five stars. September 1, 2024 through October 3, 2026 has **325 observed rows**, average rating **3.8646**, and buckets **73/13/6/26/207**. The aggregate manifest also carries count, mean, and star buckets for each of the 34 calendar months; unobserved months have a null mean. These are source-sample descriptions, not a complete-market trend or an explanation for a rating change.

The [source specification](../data/reference/walmart_local_history_source_spec_2026-10-03.json) pins each batch and saved validation hash. Reproduce and verify both per-review files and the summary without changing them:

```sh
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python scripts/build_walmart_local_history.py \
  --source-spec data/reference/walmart_local_history_source_spec_2026-10-03.json \
  --as-of 2026-10-03 \
  --output-dir data/raw/walmart_local_history/2026-10-03 \
  --summary exports/walmart_local_history_2026-10-03.json \
  --mode verify
```

For a future reviewed source set, use a new source specification and a new output directory with `--mode create`. The builder refuses an existing output path, requires file/content hashes and exact raw-page review ID/date/rating matches, and holds a changed excluded-source integrity state for review. Run it with this repository's existing `.venv`, which supplies the `src.models.portfolio` contract and its Pydantic dependency. The builder imports that contract only when a slice is built; the standalone raw-record guard and its synthetic unit test use the Python standard library. Ratings must be finite whole stars from one through five, with exact source-to-batch agreement.

The validation batch uses an older serialized contract. For in-memory validation only, the derived `normalized_value` field in each SKU identifier and the embedded top-level `content_sha256` field were omitted. The current contract then validated and reproduced the saved content hash exactly. Neither source file was edited.

The originally proposed production wave 3 batch was **excluded**. Although its saved batch file matches the historical postflight hash, two currently retained raw pages have SHA-256 values different from the `raw_evidence.evidence_sha256` values recorded by their batch rows. The manifest records those two filenames and expected/actual hashes. The saved postflight's earlier clean result does not prove present-day raw evidence integrity, so zero wave 3 rows entered this slice. Investigate the discrepancy against the original acquisition record before considering that batch again.
