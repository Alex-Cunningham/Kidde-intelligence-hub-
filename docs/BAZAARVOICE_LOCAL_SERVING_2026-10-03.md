# Local Bazaarvoice rating and review drillthrough

CODEX-ANALYTICS-009 provides an executable offline SQLite evidence layer. It does not deploy to Azure or Power BI. It preserves source observations; these are not proven unique syndicated originals or a complete client review population.

## Verified real build

Four sealed inputs contribute native January 2024 **1**, native August 2026 **18**, native September **3**, and network September **133** observations. The build serves **155 distinct source/destination identities**, with **zero conflicts, zero exclusions, and zero exact repeats** in these files. Every served identity was drilled through to its original CSV record with file, manifest and record hashes verified: **155/155**.

| Source observations | Volume | Mean rating | 1 / 2 / 3 / 4 / 5-star counts |
| --- | ---: | ---: | --- |
| Native | 22 | 4.090909 | 2 / 2 / 3 / 0 / 15 |
| Network | 133 | 4.037594 | 26 / 3 / 2 / 11 / 91 |
| Combined source observations | 155 | 4.045161 | 28 / 5 / 5 / 11 / 106 |

The exact Decimal outputs and denominators are in `exports/bazaarvoice_local_serving_2026-10-03.json`. January 2024 has one observed native review (submitted January 23, moderated January 24); August has 18 observed native reviews; September has 136 source observations. Other months in January 2024–October 3, 2026 remain null/unobserved, never zero-complete. September network records include four submission dates before the requested September 21–27 filter interval. Source dates, not the requested report interval, determine analytical inclusion. Delivery emails now verify the Review Submission Date filter specifically for native reports 274801, 274792 and 274789. Network report 274790 shows Custom and no date field; its filter-date basis remains unverified. Report timezones and publication equivalence remain unverified for all.

## Artifacts and local privacy

- Implementation: `src/intelligence/bazaarvoice_local_serving.py`.
- Builder: `scripts/build_bazaarvoice_local_serving.py`.
- Tests: `tests/test_bazaarvoice_local_serving.py`.
- Safe aggregate evidence: `exports/bazaarvoice_local_serving_2026-10-03.json`.
- **Local-only sensitive database:** `data/raw/bazaarvoice_local_serving/2026-10-03-v5/reviews.sqlite`, plus its `.sha256` seal. Never commit either the database or raw evidence. Its SHA-256 is `ff784b60535dbb439a719285d9729f50133cf5c29446b6bf457ded9e43e8f273`.

Only safe source/run hashes, aggregate counts, sidecar scope metadata, and caveats enter the JSON report. Raw review identifiers and text are excluded. The local database contains source IDs and evidence locations; drillthrough returns original raw content only to the caller, so do not print or publish that result. Earlier builds remain local historical snapshots; v5 revalidates the January-expanded corpus under strict timestamp and discrete-star checks and incorporates the native delivery-email metadata. Use v5.

## Identity, lineage, and dates

The primary key hashes the exact source kind × destination instance × Review ID tuple. Native and network observations stay separate. Exact repeated records collapse to one served identity with every raw lineage link preserved. All versions of a changed identity are excluded, including conflicts already quarantined inside a stage run and conflicts whose dates fall outside the analytical window. There is no first/last-record winner. Other quarantined identities remain excluded.

A build checks each stage seal, original file hash, raw CSV record hash, source kind, source identity, destination, submission and moderation raw values, and rating. Drillthrough rechecks current stage/raw seals. Every query verifies the local database seal. `csv_record_number` retains the stage's logical CSV-record ordinal including the header; it is not a physical text-line number when quoted text spans lines.

Submission and first-moderation raw values and source-displayed dates remain distinct. Publication, reporting and collection dates stay null because they are not established in the stage records. The native January, August and September and network September acquisition sidecars are bound to the source and manifest hashes; known requested ranges and offline staging timestamps remain separate metadata. Native report creation times and the exact delivery-receipt reference/hash are retained separately. A report creation or offline staging timestamp is not a download, review reporting, or collection timestamp. The frozen October 2 native September sidecar was preserved; the October 3 replacement supplies the new report-specific evidence. The known original download timestamp remains `UNKNOWN`.

Source-product identity and catalog join status are retained. No native/catalog match becomes an approved V2 model/SKU mapping. Network product IDs remain destination-scoped identifiers. Brand, model, generation, competitor, product class, and client retailer filters are explicitly unsupported.

The pre-existing `ReviewPerformanceRow` oracle requires a posted date and collection date. This layer leaves it unchanged rather than inventing either date or assigning sequential canonical review IDs. Rating calculations follow its integer 1–5, source-observed rating denominator contract.

## Use the local layer

```python
from datetime import date
from pathlib import Path
from src.intelligence.bazaarvoice_local_serving import (
    summarize, monthly_trends, engagement_boundary, drillthrough,
)
db = Path('data/raw/bazaarvoice_local_serving/2026-10-03-v5/reviews.sqlite')
period = dict(start=date(2026, 9, 21), end_exclusive=date(2026, 9, 28))
summary = summarize(db, **period, filters={'source_kind': 'network'})
trend = monthly_trends(db, start=date(2024, 1, 1), end_exclusive=date(2026, 10, 4))
split = engagement_boundary(db, start=date(2024, 1, 1), end_exclusive=date(2026, 10, 4))
# Local sensitive result; do not commit, log, or publish raw content.
if summary['review_keys']:
    detail = drillthrough(db, summary['review_keys'][0])
```

Supported filters are `source_kind`, exact `destination_instance`, and `source_product_id`. A product-ID filter requires source kind and, for network, destination instance to avoid mixing unrelated source IDs. Filters are SQL-parameterized. Periods are half-open and use source-displayed submission dates. Monthly trends retain partial first/last months. Missing source/date combinations return null volumes and null ratings/buckets. In an observed cohort, zero star counts are valid and reconcile to the observed integer-rated denominator. Noninteger ratings are explicitly quarantined as `noninteger_rating` by the stage. Serving refuses legacy accepted fractional ratings rather than silently dropping them from the mean. Full source timestamps are validated, including hours/minutes/seconds and optional offset; malformed trailing content is rejected. Raw date strings and source-displayed dates remain preserved without timezone conversion. The September 1, 2024 boundary is descriptive only and makes no causal claim.

For a new immutable build, invoke the builder with each explicit `--run`, each trusted `--acquisition-sidecar`, a fresh `--database` path, `--report`, `--start`, and `--end-exclusive`. It refuses to overwrite an existing database. Do not derive eligible run scopes from filenames. Raw content stays local.

## Validation and limitations

**24 focused Bazaarvoice tests pass:** twelve local-serving tests plus twelve history/staging tests. New tests prove rating arithmetic, source-date filtering, null unknown dates, original-text lineage, duplicate collapse without join multiplication, conflict exclusion within and across runs including out-of-window dates, source-grain separation, approved filter boundaries, missing-month nulls, engagement-boundary behavior, source tamper rejection, database tamper rejection, acquisition-sidecar hash binding, immutable output, and aggregate partition checks with an intentional bad partition rejected. Seven real-build acceptance checks passed: monthly/source/destination volume, rating buckets, mean rating, drillthrough-key count and key uniqueness. All 155 raw drillthroughs passed separately. Regression cases also prove fractional-star quarantine, complete timestamp validation, and rejection of legacy sealed rows with fractional stars or malformed submission/moderation timestamps. No existing immutable stage was rewritten; all real source observations retain their previous manifests and counts.

This is a functional evidence-serving layer, not client readiness. Coverage remains observed and incomplete. January 2024 historical acquisition, network report-filter meaning, source timezones, posted/submission equivalence, syndication origin, V2 identities, and client retailer mappings remain unresolved. August reconciliation against 991 is still incomplete. No source exports, production writes, Power BI changes, paid resources, or external messages were executed here.

## Updated historical inventory

`exports/bazaarvoice_monthly_batch_plan_2026-10-03.json` independently inventories all four verified runs across 34 months and 68 native/network batches. Four batches are partially observed (native January 2024, native August 2026, native September 2026, network September 2026), 64 are unavailable, and zero are proven complete. October is partial through October 3. The October 2 manifest was preserved byte-for-byte. Its acquisition-readiness decisions remain external to the planner.

Independent QA by the amazon_source worker accepted the discrete-rating and timestamp fixes using direct parser checks and a separate synthetic stage (one valid, one fractional, one invalid submission, one invalid moderation): one accepted and three appropriately quarantined, with served mean 5. No review data or immutable stage was changed.
