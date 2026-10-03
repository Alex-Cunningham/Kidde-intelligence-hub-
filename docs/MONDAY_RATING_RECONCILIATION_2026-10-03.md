# Monday rating reconciliation — two axes, one native cohort

The 2.7191 → 2.7429 result is an **all-status versus Approved-only moderation filter** over the same Jan 2024–present client-period cohort. It is **not** a before/after time result. The 3.1070 → 2.5493 result compares **Jan–Aug 2024 versus Sep 2024–Sep 2026 by UI displayed Posted date**, keeping all moderation statuses. These statements have different numerators and denominators; neither is a causal TruePoint effect. “Approved” is the source **review moderation status**, not product or Model mapping approval.

All **4,450 distinct native Review IDs** have eligible 1–5 ratings. The source UI selected the Jan 2024–present submission-filter cohort, but individual submission timestamps are blank. No 4,470 archive rows or 909 network destination observations enter these sums. The observed Posted date range ends September 30, 2026; unobserved later months are not counted as zero reviews.

| Status scope | UI Posted proxy period | Eligible n (denominator) | Rating sum (numerator) | Mean | 1★ | 2★ | 3★ | 4★ | 5★ |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| All statuses | All dates | 4,450 | 12,100 | 2.7191 | 2,309 | 159 | 106 | 225 | 1,651 |
| All statuses | Jan 1–Aug 31, 2024 | 1,355 | 4,210 | 3.1070 | 578 | 40 | 24 | 85 | 628 |
| All statuses | Sep 1, 2024–Sep 30, 2026 | 3,095 | 7,890 | 2.5493 | 1,731 | 119 | 82 | 140 | 1,023 |
| Approved only | All dates | 4,270 | 11,712 | 2.7429 | 2,190 | 154 | 101 | 214 | 1,611 |
| Approved only | Jan 1–Aug 31, 2024 | 1,317 | 4,115 | 3.1245 | 555 | 39 | 24 | 85 | 614 |
| Approved only | Sep 1, 2024–Sep 30, 2026 | 2,953 | 7,597 | 2.5726 | 1,635 | 115 | 77 | 129 | 997 |
| Rejected only | All dates | 179 | 386 | 2.1564 | 119 | 4 | 5 | 11 | 40 |
| Pending only | All dates | 1 | 2 | 2.0000 | 0 | 1 | 0 | 0 | 0 |

Exactly **180 reviews** (179 Rejected, one Pending) leave the Approved-only view; their rating sum is **388**. All-status 12,100 − 388 = Approved 11,712, and 4,450 − 180 = 4,270. In the earlier period, Approved excludes 38 Rejected (rating sum 95). In the later period, Approved excludes 141 Rejected plus one Pending (rating sum 293). Every status-period star distribution and numerator/denominator is in the separate aggregate JSON.

The moderation filter changes the all-date mean by **+0.0238 stars**. Its time-period contrast remains negative: later minus earlier is **−0.5577** for all statuses and **−0.5519** for Approved only. The moderation filter therefore does not explain the larger period contrast. It also does not prove public visibility; moderation timing and public eligibility are not verified.

## Source Product ID composition sensitivity

Product mix is a serious descriptive confounder. Across all statuses, **83 source Product IDs** appear in both Posted-date periods. Their 1,352 earlier reviews average **3.1087**; their 1,891 later reviews average **1.3517**. Holding the **earlier Product ID weights** fixed gives a later mean of **1.4607**. Separately, **96 later-only source Product IDs** contribute 1,204 later reviews averaging **4.4302**. The broad later-period 2.5493 mean combines those very different observed groups. Three earlier-only IDs contribute only three reviews.

For a more stable common subset, require at least **20 reviews per period per source Product ID**. Fourteen IDs qualify. Their 549 earlier reviews average **2.4718** and 1,074 later reviews average **1.1983**; the later mean under earlier Product ID weights is **1.2266**. Approved-only checks give the same descriptive direction: 81 common IDs (1,311 earlier / 1,788 later, means 3.1251 / 1.3400) and 14 stable IDs (537 / 1,024, means 2.4823 / 1.2012; fixed-weight later 1.2298).

This is **not** a product deterioration or portfolio-causality estimate. Source Product IDs are not approved Models; model revisions, changing collection, review selection, product exposure, moderation timing and the Posted/submission date distinction remain uncontrolled. The fixed-weight calculation holds only the observed source Product ID distribution constant within the selected subset. A presenter can say the broad rating story is composition-sensitive and that the decline also appears within the shared-ID subset; the underlying cause is open.

For the Monday demo, use the 4,450 all-status native client-period cohort as the designated headline. Show Approved-only as an explicit sensitivity filter, and display Posted-date period comparisons with their exact denominators. Do not put 2.7191 → 2.7429 on a time arrow. The receipt is built from the unchanged source CSV and pins the prior all-status and moderation JSON hashes. Run `.venv/bin/python scripts/build_monday_rating_reconciliation.py` and `.venv/bin/python -m unittest tests.test_monday_rating_reconciliation -v`.
