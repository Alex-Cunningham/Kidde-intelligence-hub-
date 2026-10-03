# Bazaarvoice historical CSV staging

This is an **offline evidence stage**, not a production ingestion path. It accepts a
native review CSV, any number of separately downloaded network CSV chunks, and a
Bazaarvoice product catalog CSV. It never collects reports, writes Azure, deploys
migrations, or changes Power BI.

## Run

From the repository root, use the actual downloaded paths:

```bash
.venv/bin/python scripts/stage_bazaarvoice_history.py \
  --native /path/to/native-august.csv \
  --catalog /path/to/bazaarvoice-product-catalog.csv \
  --output-root data/raw/bazaarvoice_historical \
  --run-id native_august_2026
```

When network chunks arrive, create **a new run** and add one `--network
/path/to/chunk.csv` for each real file. Do not reuse a run ID or append to a sealed
run. `--expected-network-chunk` may name a known expected filename; the report
will show it as missing until supplied. Omit this option if filenames are unknown.

Every run contains copied, read-only raw CSV bytes; `manifest.json` with original
filenames, SHA-256 hashes, headers, and row counts; a `manifest.sha256` seal; `staged.jsonl`;
`quarantine.jsonl`; and `august_reconciliation.json`. The CLI verifies the copied
raw bytes and derived output hashes before returning. Recheck later with
`src.processing.bazaarvoice_staging.stage.verify(Path(run_dir))`.

## Data and decision rules

- Review identity is `(source_kind, destination_instance, Review ID)`. Native
  rows use `kidde_native`; network rows use the exact destination instance.
  A repeated identical row is quarantined as a duplicate; a repeated identity
  with changed content is quarantined as a conflict. Different network
  destinations remain separate observations. This does not infer syndication
  origin or client retailer attribution.
- Raw `Review Submission Date` and `Review First Moderated Date` are retained
  separately. Derived calendar dates preserve the source's displayed date; no
  timezone or publication-date equivalence is inferred. Missing or invalid
  submission date is quarantined. Moderation is never used as submission.
- Native `Product ID` is joined exactly to the supplied catalog, with absent
  or ambiguous matches quarantined. A network `Product ID` is a destination
  listing identifier and remains `network_product_id_unmapped`; it is not
  directly joined to the catalog or to V2 canonical product identities.
- Missing Review ID, Product ID, destination, invalid date/rating, and
  duplicate/conflicting identity produce explicit quarantine reasons. Text,
  UPC, model, and all other columns remain in the hash-verified raw CSV.
- August counts are by **submission date** and distinct staged review grain.
  The client benchmark's date basis, eligible product roster, destination
  crosswalk, and coverage are still unverified. The report therefore always
  marks `client_benchmark_reconciled: false`, including when source counts
  happen to match. No absent retailer or chunk is counted as zero reviews.

The current native August evidence contains 18 rows. Its catalog join verifies
native Bazaarvoice Product IDs against the supplied 567-row catalog, not
against the unapproved V2 product proposal. August network chunks have not
been supplied to this framework, so full August reconciliation remains open.

## Strict source value validation

Discrete Bazaarvoice ratings must be integral 1–5 values; fractional ratings are quarantined as `noninteger_rating`, never silently removed from a served mean. Source dates accept `YYYY-MM-DD` or complete `YYYY-MM-DD[ T]HH:MM:SS` timestamps with optional 1–6 fractional-second digits and optional `Z` or `±HH:MM` offset. The entire value is validated; invalid clock values or trailing content quarantine the row. Raw values remain preserved and displayed dates are not timezone-converted. Existing sealed runs are not rewritten; local serving rejects legacy accepted rows incompatible with this contract.
