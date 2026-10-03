# False-alarm language validation — bounded sample

The prior Customer Voice table has **829 false-alarm/false-alert term matches**, with rating sum **1,086** and mean **1.3100**. Those are **MENTION MATCHES**, not 829 validated false-alarm complaints. A review can say it had *no* false alarms, repeat another person's complaint, describe a fault beep, or mention a real alarm. The 829 come only from the 4,450 native client-period reviews; the 4,470 archive and 909 network destination observations are excluded.

A reproducible simple random sample selected **120 of the 829 matches** (seed `20261003`, sampled without replacement after sorting source Review IDs). The sample contains 105 one-star, six two-star, one three-star, two four-star and six five-star reviews; the full frame has 742, 22, five, 15 and 45 respectively. The exact source-bound sample, full title/body and row-level labels are retained only in ignored `data/raw/monday_false_alarm_validation_2026-10-03/`. The script checks every sampled field against the source CSV and binds sample, labels and safe aggregate by SHA-256 in a private manifest.

The rubric labels **true positive** only when the review reports an experienced false or unexplained emergency alarm activation in the reviewed-device context. **False positive** means explicit absence/reduction, a feature claim, another person/device, a real alarm, or a fault/chirp without false emergency activation. **Ambiguous** means the experience, activation type or reviewed-device attribution is unclear. These are judgments about what customers reported, not independent proof that a device malfunctioned.

| First AI-assisted full-text pass | Sample reviews |
|---|---:|
| True positive | 106 |
| False positive | 10 |
| Ambiguous | 4 |
| Total | 120 |

The determinate-label precision is **106/116 = 91.38%**. Treating all four ambiguous cases as non-matches or matches gives **88.33%–91.67%** of all 120. A Wilson 95% interval for the determinate-label estimate is **84.86%–95.25%**, conditional on those single-pass labels; it omits annotation error and ambiguity and is **not** a validated population-prevalence interval. Sampling says nothing about missed false-alarm reports among reviews that do not contain these explicit terms, so recall is unknown. No estimated count of validated complaints across the 829 or 4,450 is reported.

A separate blind **second AI-assisted pass** labeled the first 30 random sample rows without reading the first labels: 25 true, three false and two ambiguous, versus 26 true, two false and two ambiguous in the first pass. The passes agree on **28/30 (93.33%)**. They disagree on sample index 14 (hypothetical/joke versus ambiguous) and 18 (title claims false alarm while the body lacks incident detail). Both are retained without forced resolution. This is useful consistency evidence, **not human adjudication or ground truth**. A qualified reviewer should resolve these cases and independently inspect a broader sample before client-facing precision or prevalence claims.

The sample also revealed a defensible rule boundary: explicit “false alarm” wording is more specific than generic “went off,” but still captures negation, feature claims and fault-language ambiguity. The published 13-concept count remains **829 mention matches**; deterministic negation filters could silently discard valid mixed reviews, so this pass does not change the rule or previous output. Presenter-safe language is: “False-alarm wording appears in 829 native reviews, averaging 1.31 stars. In a 120-review random audit, most sampled matches described a reported false activation, but the annotation is provisional and some matches describe no issue or remain unclear.” Use the private evidence lookup for exact review text before presenting a specific example.

The aggregate [validation JSON](../exports/monday_false_alarm_sample_validation_2026-10-03.json) contains no Review IDs, customer text or quotations. Run `.venv/bin/python scripts/validate_monday_false_alarm_sample.py` and `.venv/bin/python -m unittest tests.test_monday_false_alarm_sample -v` to verify the sample and labels. The original all-status and Approved-only aggregates are unchanged.
