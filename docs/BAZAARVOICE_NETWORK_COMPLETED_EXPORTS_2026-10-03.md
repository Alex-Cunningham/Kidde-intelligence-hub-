# Completed network exports and separate serving — 2026-10-03

Seven existing completed report downloads were staged into new immutable runs using the governed Bazaarvoice CSV pipeline. No report was resubmitted. Raw files remain local and ignored by Git.

| Run | Rows | Report |
|---|---:|---:|
| network_minimal_a_20261003 | 248 | 274798 |
| network_minimal_b_20261003 | 268 | 274799 |
| network_minimal_c_20261003 | 133 | 274800 |
| network_minimal_full_20261003 | 649 | 274797 |
| network_slice_a_20261003 | 375 | 274794 |
| network_slice_b_20261003 | 401 | 274795 |
| network_buffered_20261003 | 776 | 274793 |

All seven stages verify, with zero quarantined rows. Their 2,850 raw observations collapse to 776 source-destination Review IDs. Minimal A+B+C equal full minimal; early+late slices equal buffered. All shared fields agree. The minimal exports have 11 columns; the slices/buffered add Response ID and Response Submission Date. Those additional fields explain raw-record hash differences, and are explicitly distinguished from conflicting shared values. The original rows and seals are retained; no hash is rewritten.

The nonoverlapping buffered 776 and prior September 21–27 run133 form the separate 909-identity serving corpus. All seven plus that prior run contain 2,983 observations, not 2,983 reviews. No inference of unique syndicated originals is made. The native population remains separate and its v3 bundle is unchanged.

## Evidence and dates

The parent's read-only UI receipt `exports/bazaarvoice_network_completed_ui_2026-10-03.json` proves the seven new reports use **Content publish date** filters. This receipt does not cover the prior September report. Displayed report Last Run timezone remains unverified. Report creation, source publication, submission, first moderation and collection are not interchangeable.

The new buffered CSV includes 513 August Review Submission Date observations, while minimal A+B contain516 observations under August publication-filter windows. First Moderated August also counts516, but equality does not prove field equivalence. Five buffered rows have first moderation before submission. The separate serving trend uses the CSV's explicitly labeled Review Submission Date, preserving its raw timestamp and unknown timezone. Per-review published and collection timestamps remain null.

The benchmark991 is not reconciled. Under candidate destination label comparisons, August publication-window counts are Home Depot358, Walmart115, Home Depot Canada9, Canadian Tire34. Walmart differs from benchmark109; Canadian Tire is outside its roster. Amazon482 and Costco US4/Canada10 are not supplied. Native Kidde evidence is separate. Matching two aggregate counts does not establish a governed retailer crosswalk or complete client population.

## Executable output

- `src/processing/bazaarvoice_staging/network_reconciliation.py`: exact shared-field overlap checks, duplicate and conflicting identity rejection, explicit column-projection differences.
- `data/raw/bazaarvoice_historical/network_observed_union_20261003.sqlite`: 909 unique served identities, zero excluded, all909 raw drillthroughs verified. Database SHA256 `1b63011186e8a8b6cd12e096d79dd0e9ed626245c6bc1aa992ab4958f8122713`.
- `scripts/build_network_v2_evidence.py`: verifies database/stage/source/record hashes and exports a separate fact.
- Final private bundle `data/raw/network_v2_integration/full_v3_2026-10-03/`: NetworkReviewExplorer.csv909, NetworkDate.csv, NetworkMonthlyTrend.csv34, NetworkCoverage.csv and NetworkMeasures.dax. Earlier incomplete/full and v2 directories are not the final artifact.
- Rating sum3,640; 143 unique destination+Product ID pairs map bijectively to143 source product keys. Network Product IDs are not joined to native catalog IDs. Brand/model/generation remain blank and unapproved.
- DAX uses separate Network measures, KEEPFILTERS for rating intersections, COALESCE for absent numerator categories, and blank empty-denominator behavior. It has not been run in Power BI's engine. Companion PBIP construction and runtime approval are separate workstreams.

Safe aggregate receipts: `bazaarvoice_network_overlap_2026-10-03.json`, `bazaarvoice_network_serving_2026-10-03.json`, `bazaarvoice_network_reconciliation_2026-10-03.json`, and `network_v2_integration_2026-10-03.json` under exports. No raw review ID/text is included in those receipts.

Independent QA re-read all909 original CSV records and verified identity, destination, Product ID/name, rating, title/text, both raw dates, source hashes, record lineage, and product-key grain with zero mismatches. Four overlap tests and three converter tests cover optional-column projections, shared-field conflicts, duplicate/destination identity, quoted multiline Unicode CSV roundtrip, decimal-form discrete rating normalization, null monthly gaps, invalid receipt and database tampering, and immutable outputs. Complete final suite: 517 tests pass in4.182 seconds. The guarded exporter regenerates the final bundle byte-for-byte; deliberately resealed fractional-rating/product/date/rating mismatches fail before output creation. Final results and file hashes are in `exports/network_v2_acceptance_2026-10-03.json`.
