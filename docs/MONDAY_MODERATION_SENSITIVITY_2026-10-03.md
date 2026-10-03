# Monday Customer Voice moderation sensitivity — local aggregate delta

This is a **separate sensitivity analysis** of the user-designated 4,450 native client-period reviews. It does not replace the all-status population or the pinned Customer Voice output. The source UI selected the Jan 2024–present cohort; individual Review Submission Dates remain unverified, and every period below uses the UI displayed **Posted** date as a proxy. The cohort includes 4,270 Approved, 179 Rejected and one Pending review. The meaning and timing of moderation status relative to public visibility are unverified.

The Approved-only filter removes 180 reviews, or **4.04%** of the cohort. Those excluded reviews average 2.1556 stars, versus 2.7429 among Approved reviews. Removing them raises the all-period average from **2.7191 to 2.7429** (+0.0238 stars) and lowers the 1–2 star share from **55.46% to 54.89%** (−0.57 percentage points). This is a small sensitivity relative to the observed early/later rating gap; it is not evidence that moderation caused the gap or that Approved reviews are an unbiased public sample.

| UI Posted proxy period | All statuses n / average | Approved n / average | Average shift | 1–2 star share, all / Approved |
|---|---:|---:|---:|---:|
| Jan–Aug 2024 | 1,355 / 3.1070 | 1,317 / 3.1245 | +0.0175 | 45.61% / 45.10% |
| Sep 2024–Sep 2026 | 3,095 / 2.5493 | 2,953 / 2.5726 | +0.0233 | 59.77% / 59.26% |

The later-minus-earlier average remains negative: **−0.5577 stars** with all statuses and **−0.5519** with Approved only, a **0.0058-star** gap change. The descriptive direction therefore survives this moderation filter. Review selection, product mix, submission-date ambiguity and source coverage still prevent an agency effect or product deterioration inference.

## Thirteen-concept sensitivity

The table compares term matches in all statuses with Approved only. A review can match several concepts. Shares are within the corresponding all-status or Approved-only period denominator. “Shift” is Approved minus all in **percentage points** over the whole cohort. These are lexical candidates, not validated complaint or praise rates.

| Concept | Matches all / Approved | Overall share shift | Early share all / Approved | Later share all / Approved |
|---|---:|---:|---:|---:|
| Nuisance alarms | 165 / 160 | +0.04 | 4.13% / 4.02% | 3.52% / 3.62% |
| False alarms | 829 / 790 | −0.13 | 16.97% / 16.63% | 19.35% / 19.34% |
| Installation | 1,820 / 1,779 | +0.76 | 49.52% / 49.96% | 37.12% / 37.96% |
| Setup | 323 / 315 | +0.12 | 4.13% / 4.25% | 8.63% / 8.77% |
| Battery | 1,641 / 1,600 | +0.59 | 46.13% / 46.32% | 32.83% / 33.53% |
| Chirping | 788 / 760 | +0.09 | 17.34% / 17.46% | 17.87% / 17.95% |
| Connectivity | 441 / 421 | −0.05 | 5.39% / 5.39% | 11.89% / 11.85% |
| Replacement | 1,188 / 1,149 | +0.21 | 25.61% / 25.82% | 27.17% / 27.40% |
| Reliability | 656 / 630 | +0.01 | 10.85% / 10.93% | 16.45% / 16.46% |
| Ease of use | 1,341 / 1,313 | +0.61 | 36.09% / 36.45% | 27.53% / 28.21% |
| Instructions | 319 / 313 | +0.16 | 7.01% / 7.06% | 7.24% / 7.45% |
| Support | 162 / 150 | −0.13 | 2.36% / 2.28% | 4.20% / 4.06% |
| Longevity | 757 / 735 | +0.20 | 18.75% / 18.83% | 16.25% / 16.49% |

The largest overall concept-share movement is **+0.76 point** for installation; every concept moves by less than one point. The later-period lexical-share increases for connectivity and reliability remain visible under Approved only, but their term matches still require context and product-relevance adjudication. The original private finding lookup and 26-example manual review remain the appropriate starting point for reading specific reviews; this aggregate delta publishes no Review IDs or text.

## Demo use and verification

For a client-period demo, keep **4,450 all-status native reviews** as the designated cohort headline, with its moderation composition visible. An Approved-only toggle or small sensitivity card can show 4,270 reviews, +0.0238 average stars and the nearly unchanged period gap. Label both time views “UI Posted proxy.” Do not translate Approved into public-visible coverage, replace the default silently, or infer causality from either view.

The source and baseline are pinned by SHA-256 in the new output. Run `.venv/bin/python scripts/build_monday_moderation_sensitivity.py` and `.venv/bin/python -m unittest tests.test_monday_moderation_sensitivity -v`. Four focused tests verify the status partition, period/month/concept reconciliation, baseline hash and aggregate privacy. No PBIP, network, source, cloud or production state was changed.
