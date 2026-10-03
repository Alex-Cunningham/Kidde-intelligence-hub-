# Bazaarvoice August network pilot 274808: offline validation

Report 274808 was requested once with a **Content publish date** filter of 2026-08-01 through 2026-08-31, a 2,000-row cap, and 15 selected fields. The original delivered CSV is held in `data/raw/network_pilot_274808_2026-10-03/` with independently recorded SHA-256 `bee68840b6002b5e663b73a8b7ba0ac8f9be6fec844c7304bd245665acaee177`. It is local raw evidence, not a Git artifact or a production load.

Reproduce the aggregate receipt using the original CSV and its separately recorded hash:

```sh
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python scripts/validate_august_network_pilot.py \
  --source-csv data/raw/network_pilot_274808_2026-10-03/Bazaarvoice_Kidde_V2_authorized_identity_pilot_August_2026_2026_10_03_21_24.csv \
  --source-sha256 bee68840b6002b5e663b73a8b7ba0ac8f9be6fec844c7304bd245665acaee177 \
  --output exports/august_network_274808_validation_NEW.json
```

The output path must be new. The validator verifies the original byte hash, exactly the selected 15-column set, row widths, destination-review grain, dates, ratings, response fields, and the hashes of the sealed native and network comparison CSVs. It writes aggregate counts and hashes only. It does not copy review text or IDs, infer syndication origins, promote cross-source identities, or write to Azure or Power BI. `Response Submission Date` is an unzoned `YYYY-MM-DD HH:MM:SS` wall-clock value; review submission and first-moderated fields are `YYYY-MM-DD` days. A Content publish filter does not supply a per-review publish timestamp or prove that submission dates fall inside August.

The final receipt is `exports/august_network_274808_validation_v4_2026-10-03.json`; v1–v3 are superseded validation attempts retained to make parser corrections auditable. It reports 516 rows and 516 distinct destination-review keys, with no duplicate destination key, no response-ID duplicate, no 15-field or rating failure, and no shared-field mismatch against the sealed 909-row network corpus. All 516 keys already occur in that corpus. The exact Review ID string intersection with the 4,450 native observations is zero; this does not prove no shared syndicated originals. Destination counts are 358 Home Depot US, 115 Walmart, 34 Canadian Tire, and 9 Home Depot Canada.

The CSV submission-date range is 2026-07-28 through 2026-09-04: 508 rows have August submission dates and 8 do not. Five rows have first-moderated dates before submission dates, and three have response dates before submission dates at the available day granularity. These are source chronology review flags, not values to repair or discard automatically. The receipt status is `HOLD_SOURCE_CHRONOLOGY_REVIEW`. The separate Connections UI date-range count is 514; the prior Content publish-filter count is 516. Their filter semantics and eligible populations are not proven equivalent, and none of these counts establishes coverage of the 991-row client benchmark.
