> Superseded historical snapshot. Current demo flow defers network clarification/export, uses80visuals, and deployment v6. Do not use the earlier next-action or v5 current-hash statements below. See MONDAY_INTERNAL_DEMO_FLOW_2026-10-03.md and the latest autonomous handoff.

# Hostile QA of Monday Customer Voice package — 2026-10-03

This is a read-only, skeptical-client audit of `scripts/build_monday_intelligence.py`, `exports/monday_intelligence_2026-10-03.json`, `docs/MONDAY_INTELLIGENCE_2026-10-03.md`, and the quarantined native source CSV. No source rows, review IDs, customer text, model mappings, Power BI, production data, or approvals are changed here.

## Verdict

**Conditional internal exploratory use; not client-ready as validated customer sentiment.** The source count, hash, rating sums, period counts, all 33 monthly counts/sums, all 182 Product ID counts/sums, and all 13 requested-concept counts, means, and period splits independently reconcile. The package correctly calls its dates a UI `Posted` proxy, keeps 179 rejected and one pending observation visible in scope, and avoids calling source Product IDs approved models. Its strongest numeric statements are descriptive source observations.

## Actionable defects

1. **Resolved during QA: the 13 requested concepts now have separate outputs.** The initial ten umbrella groups merged nuisance/false alarms, installation/setup, and battery/chirping. The worker added thirteen child concept counts, means, 1–2/4–5-star counts, period shares/rates and top source Product IDs; the umbrella groups now reconcile to the relevant unions. Generic `went off` language was removed from the nuisance/false umbrella. The initial 1,419 umbrella hits dropped to **960** after that correction. These remain unvalidated lexical candidates; the change is a measurement-design fix, not a claim that 960 reviews express complaints.
2. **The presenter categories are candidate queues, not validated drivers or new problems.** The report now includes ten positive and thirteen negative source Product ID rating candidates, nine persistent low-star lexical groups, and two groups with higher later lexical share. It gives the 8/25-month denominators and warns that dates, source exposure and Product ID mix are unverified. A star band does not classify sentiment toward the matched feature, and the private finding lookup deliberately labels its 141 selected rows as unvalidated context. Before showing a specific review as evidence for a theme, a human must check the statement, polarity, product relevance, moderation state and originating period.
3. **Manual context evidence is bound but prevalence remains unvalidated.** The worker retained a private 26-row check with one low-rated and one high-rated example for each of the 13 concepts. The builder validates all 26 source Review IDs, ratings and lexical concept matches; I independently rechecked ID/rating pairs and two examples per concept. Its context labels include eight complaints, eight positive contexts, three incidental mentions, two explicit absences, two mixed contexts and three other/uncertain contexts; one example refers to a prior product. The `private_manifest.json` hashes the source CSV, public aggregate and all 11 private CSVs, including the manual check; every hash independently matched. The separate unsupported 30-instance claim was removed from the final report. This purposive selection cannot estimate precision, recall or prevalence.

## Quantitative stress tests and limits

- Overall early/later means **3.1070 → 2.5493** and 1–2-star shares **45.61% → 59.77%** match the source. Approved-only means are **3.1245 → 2.5726**, so including rejected observations does not alone create the decline. This is still not a public-visible denominator: there are **38** early and **141** later rejected reviews, plus one later pending review.
- Product composition is highly concentrated. The 14 Product IDs with at least 20 reviews in each window contain 1,623 observations and have equal-ID means **2.2634 → 1.2313**. Eighty-three IDs occur in both windows and have equal-ID means **2.3506 → 1.7640**. The decline remains under these fixed-ID diagnostics, but neither controls cohort selection, review acquisition, product revision, moderation, or sales exposure. Product-level changes are not product deterioration evidence.
- January 2024 has one observed row; January and February 2026 have three each. Empty or thin UI `Posted` proxy months are **unknown customer activity**, not zero demand. Calendar-month rate comparisons describe this captured sample only.
- The raw source has **4,450 unique native Review IDs**, **4,270 Approved**, **179 Rejected**, and **1 Pending**. Individual submission-date fields are blank. The UI selection filter and displayed `Posted` date must remain distinct in every future report and Power BI field label.

## Acceptance boundary

Before client use, require a representative adjudicated sample with known selection probabilities or a validated classifier; source Product ID and moderation/period cuts; explicit unknown-coverage labels; and product/variant governance. Keep review text and stable IDs private. The current package is useful for choosing human review queues and testing measurement design, not for validated theme prevalence, product quality, agency impact, or historical demand claims.

## Separate v5 release packet audit

This check concerns the offline deployment packet, not the Customer Voice analysis above. All ten source artifact SHA-256 values in `exports/v2_production_package_2026-10-03_v5/release.json` and all five packet-file hashes match current files. SQL 011 and 012 have the same hashes as v4. Both v5 approval templates remain `approved=false` with no approver. A synthetic cursor verified the migration guard probes all 12 named identity tables and eight named serving views; collisions on the first and last names in each set fail before SQL execution. Equal native/network Review ID strings remain an unresolved network candidate (one candidate, zero verified), so string equality does not deduplicate or promote a network review. The focused network, adversarial deployment and package tests pass **22/22** after a test-file indentation defect was corrected during QA. No Azure write or live production execution was tested here.

## Monday demo and browser receipt cross-check

The final quantitative report and builder have SHA-256 `ebc6f652d6b196bd2cd0838ef80587db37fe7777041b0bb2de6cb936803cf9a1` and `ebd24b0624ef6807620f65c38c653ab096b249a48fb88ced4e15d7ec216cc95a`; the aggregate JSON is `331edebc55486883556c16ff1ed6da6440d2e202f9179f6a5db9cb7ae9672146`. The [demo flow](MONDAY_INTERNAL_DEMO_FLOW_2026-10-03.md) quotes the same 4,450/12,100 native source math, star percentages, 1,355/3,095 period counts, and 13-concept examples. Its 578-review Service report is explicitly identified as a separate older asset. No scope or causal conflict was found in the demo flow.

The [browser QA](MONDAY_BROWSER_QA_2026-10-03.md) matches its saved receipt. All 45 private screenshot/DOM evidence hashes match. The eight Connections retailer cells sum to **15,507** displayed entries; the four nonzero August cells sum to **514**. These are UI display counts with unverified underlying date semantics, not canonical review identities. The browser notes correctly keep the older Service report's 578 Overview versus 342 Customer Voice denominator unexplained, and they do not claim that Service rendering proves local V2 rendering.

## Skeptical-reviewer issue ledger

| Question | Answer supported now | Remaining limit |
| --- | --- | --- |
| Why trust the rating and volume math? | 4,450 distinct native IDs, rating sum 12,100, buckets, periods and months reconcile to a hash-bound source. | Completeness across retailers and public visibility remain unproved. |
| Which denominator and date? | Native UI submission-filter cohort; `Posted` display date is the time proxy; Approved/Rejected/Pending are 4,270/179/1. | Individual submission timestamp and timezone are unknown. |
| What changed before/after September 1, 2024? | Captured mean 3.1070→2.5493; low-star share 45.61%→59.77%; unequal windows disclosed. | Capture, product mix, moderation and sales exposure prevent causal or market-trend claims. |
| Which retailers drive the 4,450? | No governed retailer attribution for this native cohort. Separate Connections UI has a retailer composition of 15,507 displayed entries. | Destination entries cannot be joined into native volume or treated as unique originals. |
| Which models/products drive it? | 182 observed source Product IDs; the report shows high-volume and period examples. | 160 code-match rows are proposals; model, SKU, pack and generation approval remain open. |
| What are customers saying, and can I see reviews? | Thirteen lexical concepts and a private finding lookup; 26 source-bound context examples are manually annotated. | Theme prevalence and polarity across the cohort are unvalidated; no private text/ID is in public exports. |
| Are syndicated reviews counted twice? | The 909 network destination observations are excluded from the 4,450 native denominator; equal ID strings never promote a network original. | Network-only canonical reviews and global distinct customer count remain unknown. |
| Why differ from August's 991/3.6? | The demo separates the August retailer benchmark from native and network grains; Amazon 482, Costco 14 and Kidde.com 19 are not inferred into Connections. | Retailer-specific date/scope differences and 991/990/989 source inconsistency are unresolved. |
| Can I compare First Alert or generations? | Five feature-based comparison candidates and seven manufacturer replacement assertions are reviewable. | No comparable review cohort, effective period, or mapping is approved. |
| Can I filter by retailer or drill through in V2? | Older seven-page Service report renders some retailer filters; review evidence page renders. | Local six-page V2 interactions and routed drillthrough remain untested. |
| Does the live report show V2? | No; the open Service asset has seven pages, 578 reviews and September 17 refresh. | Local V2 runtime/render/PDF acceptance awaits the separate gate. |
| What exact action remains human-owned? | Approval of bounded network CSV delivery or a stable-ID export; production, Power BI publishing, taxonomy, comparison and generation approvals are separate. | No email/export, Azure write, report publication, or taxonomy approval was executed. |
