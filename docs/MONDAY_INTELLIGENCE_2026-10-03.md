# Monday Customer Voice intelligence — local internal review

## Scope and use

This analysis covers **4,450 distinct native Bazaarvoice Review IDs** selected by the source UI's Jan 2024–present submission filter. Their individual Review Submission Date fields are blank. Every time series below uses the **UI displayed Posted date as a proxy**, from January 23, 2024 through September 30, 2026. The source includes 4,270 Approved, 179 Rejected and one Pending review. It is a source-candidate population, **not** a public-visible-only sample, an all-source canonical customer total, or a validated measure of reviews submitted in a given month. The 4,470 native archive reviews and 909 network destination observations are excluded. Source Product IDs are used as observed; no Model, generation, or cross-source identity is approved.

The reproducible script verifies the source CSV against its manifest hash before analysis. Aggregate, review-safe results are in `exports/monday_intelligence_2026-10-03.json`. Private CSVs under ignored `data/raw/monday_intelligence_2026-10-03/` provide monthly, Product ID/period, theme-summary and review-level lexical-evidence tables for local Power BI preparation. The review-level file contains IDs and text and must stay private. No PBIP or cloud data was changed.

## Rating and volume findings

**Overall:** 4,450 reviews, rating sum 12,100, average **2.7191/5**. The 1–2 star share is **55.46%** (2,468); the 4–5 star share is **42.16%** (1,876). These are rating distributions of captured source candidates, not net sentiment labels. Every one of the 33 observed monthly buckets reconciles to the review-level total.

| UI Posted proxy period | Reviews | Average | 1–2 star share | 4–5 star share | Reviews per calendar month |
|---|---:|---:|---:|---:|---:|
| Jan–Aug 2024 (8 months) | 1,355 | 3.1070 | 45.61% | 52.62% | 169.38 |
| Sep 2024–Sep 2026 (25 months) | 3,095 | 2.5493 | 59.77% | 37.58% | 123.80 |

The later period is **0.5577 stars lower**, with a **14.16 percentage point higher 1–2 star share** and **15.04 point lower 4–5 star share**. Its observed monthly review volume is **26.9% lower** using equal calendar-month units. These are descriptive differences. Uneven source capture, moderation mix, product mix and unknown submission timing preclude an agency-effect or demand claim. January 2024 has one captured review; January and February 2026 have three each. Isolated months should not be read as stable trends or as zero actual customer activity.

The observed monthly pattern is especially uneven: March–April 2024 have 744 reviews averaging about 4.20, whereas May–August 2024 have 541 averaging about 1.39; April–June 2026 have 519 averaging about 4.79. That swing is a reason to inspect source/product composition and collection coverage before narrating a customer-experience turning point.

## Source Product ID findings

Product comparisons require at least **20 reviews in each period**; 14 of 182 Product IDs meet that threshold. Counts are source Product IDs, not approved model families, and the two periods have 8 and 25 calendar months respectively. These comparisons do not control for product revision, promotion, moderation or review acquisition.

| Source Product ID | Earlier n / avg | Later n / avg | Change | Later/earlier monthly volume rate |
|---|---:|---:|---:|---:|
| 20SD10 | 49 / 4.8776 | 53 / 1.2264 | -3.6512 | 0.3461 |
| 20SA10 | 45 / 4.8222 | 49 / 1.2245 | -3.5977 | 0.3484 |
| 30CUD10 | 47 / 4.8511 | 31 / 1.2903 | -3.5608 | 0.2111 |
| 20SAR | 47 / 4.8298 | 37 / 1.4324 | -3.3974 | 0.2519 |
| P4010LDCS-W | 24 / 1.0000 | 55 / 1.1818 | +0.1818 | 0.7333 |
| KN-COSM-IBA | 28 / 1.5714 | 95 / 1.6632 | +0.0918 | 1.0857 |

The four large downward differences merit review-level and source-coverage investigation; they do **not** establish product deterioration. The two largest eligible improvements are small and remain at low average ratings, so describing them as a resolved customer issue would overstate the evidence. Product volume changes are exposure-adjusted to calendar months but do not measure sales or installed base.

High-volume low-rated source IDs include 900-CUAR (n=206, mean 1.0922), P4010ACSCO (184, 1.0543), and P4010DCS-W (144, 1.0833). High-volume positively rated IDs with at least 50 reviews include 30CUAR (56, 4.5714), 30CUDR (51, 4.6471), and 20SAR-W (50, 4.8200). This identifies review queues for human inspection; it is not a model-level quality ranking because model mappings and source capture are unapproved.

## Language evidence and validation boundary

The script checks title plus body for **multi-label lexical candidates**: nuisance/false alarms, install/setup, battery/chirping, connectivity, replacement, reliability, ease of use, instructions, support and longevity. A review may match multiple themes. The counts below are **term matches**, not validated meanings or complaint counts. A review's stars do not establish whether a matched phrase praises or criticizes that feature.

| Candidate theme | Term-matched reviews | 1–2 star reviews within matches | 4–5 star reviews within matches |
|---|---:|---:|---:|
| Battery/chirping | 1,961 | 945 | 970 |
| Install/setup | 1,987 | 694 | 1,244 |
| Nuisance/false alarms | 960 | 872 | 81 |
| Ease of use | 1,341 | 86 | 1,225 |
| Replacement | 1,188 | 850 | 308 |
| Longevity | 757 | 525 | 214 |
| Reliability | 656 | 436 | 203 |
| Connectivity | 441 | 167 | 250 |
| Instructions | 319 | 122 | 188 |
| Support | 162 | 146 | 13 |

Exploratory rule QA found context errors: an initial broad alarm-activation rule matched a successful smoke detection, so the current nuisance rule excludes generic activation wording. Reliability language can be positive assurance, longevity wording can be speculation, and an app mention can be setup praise rather than a connectivity issue. The retained, reviewable 26-example manual check is described below; neither this rule QA nor that purposive sample estimates precision or recall. No Review ID or full customer text appears in the aggregate output.

Before client-facing claims about theme prevalence, a reviewer should adjudicate a stratified sample by theme, star band, source Product ID and period; label theme presence, polarity, negation and product relevance; measure agreement and error rates; then revise rules or build an approved classifier. Keep representative evidence only in the private review-level file. A search hit or star rating alone is insufficient validation.

## Thirteen requested concepts and presenter views

The 13 concept rules below split nuisance from explicit false alarms, installation from setup, and battery from chirping. The ten theme groups above are unions for these split pairs. **All concept rows are lexical candidates**: a phrase such as “fewer false alarms” matches a positive review, and “beeping” may describe the prior device. The table gives review-level average and star-band context, not validated feature sentiment. The Product IDs are observed source identifiers, not approved models. Each concept's private `finding_id` is `concept:<concept name>`; it joins to `finding_evidence_lookup.csv` for title/body, stars, date proxy, moderation status and source Product ID.

| Concept | Term matches | Mean rating | 1–2 / 4–5 stars | Earlier / later n | Earlier / later share | Top source Product IDs |
|---|---:|---:|---:|---:|---:|---|
| Nuisance alarms | 165 | 1.67 | 137 / 24 | 56 / 109 | 4.1% / 3.5% | P4010ACSCO, P4010ACS, P4010ACS-W |
| False alarms | 829 | 1.31 | 764 / 60 | 230 / 599 | 17.0% / 19.4% | P4010ACS, P4010ACSCO, P4010DCS-W |
| Installation | 1,820 | 3.42 | 676 / 1,101 | 671 / 1,149 | 49.5% / 37.1% | 900-CUAR, P4010ACSCO, 20SD10 |
| Setup | 323 | 4.56 | 27 / 288 | 56 / 267 | 4.1% / 8.6% | COPDLQW, COPDW, RGCUDR-RW |
| Battery | 1,641 | 3.28 | 674 / 924 | 625 / 1,016 | 46.1% / 32.8% | 900-CUAR, KN-COSM-IBA, 20SD10 |
| Chirping | 788 | 2.06 | 574 / 197 | 235 / 553 | 17.3% / 17.9% | 900-CUAR, KN-COSM-IBA, i9010 |
| Connectivity | 441 | 3.34 | 167 / 250 | 73 / 368 | 5.4% / 11.9% | COPDLQW, RGSDR-RW, COPDW |
| Replacement | 1,188 | 2.10 | 850 / 308 | 347 / 841 | 25.6% / 27.2% | 900-CUAR, KN-COSM-IBA, P4010ACS |
| Reliability | 656 | 2.30 | 436 / 203 | 147 / 509 | 10.8% / 16.4% | 900-CUAR, P4010DCSCO-W, P4010ACSCO |
| Ease of use | 1,341 | 4.62 | 86 / 1,225 | 489 / 852 | 36.1% / 27.5% | 20SD10, 20SAR-W, COPDLG |
| Instructions | 319 | 3.39 | 122 / 188 | 95 / 224 | 7.0% / 7.2% | COBDL10, PRO-2.75BC-1, 30CUDR |
| Support | 162 | 1.40 | 146 / 13 | 32 / 130 | 2.4% / 4.2% | 900-CUAR, P4010ACS, P4010ACSCO |
| Longevity | 757 | 2.20 | 525 / 214 | 254 / 503 | 18.7% / 16.3% | i9010, KN-COSM-IBA, P4010ACSCO |

The earlier/later shares use 1,355 and 3,095 reviews as denominators. The local concept CSV also provides matched reviews per calendar month (8 and 25 month denominators). Concepts overlap, so their counts must not be added. The script computes the table from title and body; a reviewer must confirm the actual meaning, polarity, product relevance and date in specific reviews before a claim is used externally.

The presenter exports expose four **candidate** lists and a private evidence lookup:

- `top_positive.csv`: 10 source Product IDs with at least 50 reviews and mean rating at least 4; ordered by 4–5 star count. This is a high-volume rating view, not a finding that each feature is praised.
- `top_negative.csv`: 13 source Product IDs with at least 50 reviews and mean rating at most 1.5; ordered by 1–2 star count. The three largest are 900-CUAR, P4010ACSCO and P4010DCS-W, with 206, 184 and 144 reviews respectively.
- `persistent.csv`: nine groups with at least 100 low-star term matches spanning at least eight observed UI-Posted quarters. “Persistent” means recurring in this captured cohort; it does not prove ongoing product failure or complete quarter coverage.
- `emerging.csv`: connectivity and reliability groups pass the descriptive threshold of at least 30 later term matches and a five-point rise in review share. Connectivity rises from 5.39% to 11.89% (+6.50 points); reliability from 10.85% to 16.45% (+5.60 points). These may reflect product mix and source coverage. “Emerging” means increased lexical share in this cohort, not a newly arising customer issue.

Every list row has a `finding_id`; the private `finding_evidence_lookup.csv` gives up to three deterministic review examples per finding, usually two low-star and one high-star when both exist. These are **inspection starting points, not statistically representative evidence**. Spot checks show a connectivity match can refer to wiring harnesses and a reliability match can praise a product that “will not fail.” A tiny manual sample can validate the interpretation of selected reviews, but it cannot validate prevalence or an entire candidate theme. The lookup stays under ignored `data/raw/` and must not be copied into a public artifact.

A second bounded manual check reviewed **26 source-bound examples**, one low-rated and one high-rated for each of the 13 concepts. The private `manual_context_spot_check.csv` records the exact Review ID, rating, product relevance and adjudicated context for those examples. The builder verifies all 26 IDs, ratings and concept matches against the source CSV, then hashes this file and every private serving CSV in ignored `private_manifest.json` with the source and aggregate JSON hashes. The check supports only these examples, not the theme totals. It shows why both polarity and product relevance matter:

| Concept | Low-rated example | High-rated example |
|---|---|---|
| Nuisance alarms | Unexplained repeated activation | Explicitly says the alarm is not overly sensitive |
| False alarms | Repeated false alarms | Explicitly says no false alarms |
| Installation | Installation is background to a later error | Easy bracket mounting |
| Setup | Setup is mentioned but sounding is the complaint | Simple app/WiFi setup |
| Battery | Battery checks are background to failed smoke response | Praises never-change backup battery |
| Chirping | Test beep is background to failed smoke response | Beeping belonged to the prior alarm |
| Connectivity | Replacement reportedly fails to link to system/WiFi | App appears to work well |
| Replacement | Plans to use another alarm after failed test | Says replacing old wiring was simple |
| Reliability | Reports failed smoke response | Praises reliability |
| Ease of use | Hush button difficult to use | Praises app-alert convenience |
| Instructions | Says key-safe instructions were poorly written | Praises extinguisher instructions |
| Support | Service advice followed by continued false alarms | First difficult call followed by a good resolution |
| Longevity | Reports failure after about six months | Claims long life without a verifiable duration |

These examples are selected to test contrasting contexts, not sampled to estimate error rates. They can ground a carefully attributed example after a human checks the full private text; the broader prevalence, product-class and trend claims remain unvalidated. The source spans alarms, extinguishers and accessories, which further limits a single product-family interpretation.

A fixed source Product ID check reduces one composition concern without resolving selection bias: among 14 IDs with at least 20 reviews in each period, 549 earlier reviews average 2.4718. Applying their **earlier Product ID weights** to later means gives 1.2266 (1,074 later reviews across those IDs). This subset also declines, but it is not a product deterioration estimate: within-ID review selection, moderation, date semantics and product revisions remain unknown. The all-cohort period comparison should be presented as a captured-review distribution, not a TruePoint effect.

## Reproduction and acceptance

Run `.venv/bin/python scripts/build_monday_intelligence.py`, then `.venv/bin/python -m unittest tests.test_monday_intelligence -v`. The focused tests check source hash and candidate scope, 4,450/12,100 reconciliation across periods and months, Product ID grain and comparison threshold, the 13 concept/group containment rule, populated presenter lists, and that aggregate JSON excludes review IDs and text. The outputs are local preparation for a future Power BI layer. The existing PBIP remains subject to its separate Windows refresh, render and interaction gate; this analysis does not change that gate.
