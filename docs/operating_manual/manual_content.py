TITLE='Kidde Intelligence Hub Operating Manual'
SUBTITLE='Dashboard use data operations recovery and reporting'
SECTIONS=[('Purpose ownership and operating standard',
  ['This manual enables any trained, authorized team member to use the six-page Kidde dashboard, produce '
   'reproducible reports, supervise data updates and diagnose failures without relying on one person’s '
   'memory. It covers the replacement dashboard, the private reporting service and the weekly GitHub '
   'workflow verified on November 12 2026. Ownership remains under the existing account. No individual '
   'backup is assigned.',
   'Use roles throughout the procedures: dashboard operator, analyst, technical operator and release '
   'approver. The operator runs the written steps; the technical operator investigates source or deployment '
   'failures; the release approver accepts governed changes. Reading this manual does not grant account '
   'access or authorize production SQL changes, export deliveries or public sharing.',
   'The operating standard follows the E-Myth approach of defining the result, assigning responsibility, '
   'documenting repeatable steps and measuring the outcome. A process is complete only when its acceptance '
   'evidence exists. A scheduled job, prepared file or green unit test is not proof of successful source '
   'collection.',
   'Current outcome: private ChatGPT reporting is deployed against the sealed approved release. The prepaid '
   'provider workflow is deployed; its November 12 cloud pilot captured 60 records from Lowe’s, Best Buy and '
   'Home Depot with valid response schemas. These remain observed evidence, not accepted additions. Walmart '
   'retains an attribution hold. Target, Amazon and Kidde.com unattended routes and candidate-to-release '
   'publication remain pending.']),
 ('Current release and known boundaries',
  ['The replacement report is Kidde Recovery Dashboard — Pro — 2026-11-05 in My workspace. Its report ID is '
   'b4918716-5cb3-4644-bacd-a541bd3f8935 and semantic model ID is 0b7a2f44-54b1-4565-a66d-415188d9cad7. Do '
   'not use the original report or original semantic model as the recovery target. That older system has a '
   'separate regional incident history.',
   'The rebuilt release contains 35,465 distinct observation keys overall and 23,068 observations dated '
   '2026. The seven approved retailers contain 33,485 overall and 21,088 dated 2026. These are different '
   'populations. The default Kidde January–October view shows 15,337 Total Ratings, 12,256 Total Reviews, '
   '3.98 Rating Score, 73.7% four–five stars and 22.0% one–two stars. Those Overview values were checked '
   'live on November 12. Compare also showed First Alert at 4,497 ratings and 3,470 written reviews for its '
   'displayed 2026 period through November 5.',
   'The approved retailer display scope is Amazon, Best Buy, Home Depot, Kidde.com, Lowe’s, Target and '
   'Walmart. Home Depot is backed by Home Depot US in this rebuilt release. Do not silently fold Canadian '
   'destinations into that source. Other retained destinations remain outside the default totals. Lowe’s is '
   'included for competitor coverage; a zero Kidde population is an expected empty state.',
   'The protected native snapshot is separate: 4,450 reviews, 2.72 average rating, 4,270 Approved, 179 '
   'Rejected and 1 Pending. It is not the Kidde.com retailer total and must not be appended to the '
   'destination table merely to increase volume. Existing identity quarantines and held revisions remain '
   'outside ordinary additions.',
   'Important boundaries: the dashboard is a preserved release, not an automatically refreshed SQL feed. '
   'Newer captured additions can exist in staging without being live. Source completeness is partial unless '
   'a defined source denominator is reconciled. The November 11 presentation PDF combined captured ratings '
   'with separate manual and selected-listing benchmarks; it is not a numerical acceptance baseline for this '
   'dashboard.']),
 ('Start a session and answer a simple question',
  ['Procedure USE01. Owner: dashboard operator. Trigger: opening the dashboard for analysis or a meeting. '
   'Inputs: authorized Microsoft account and the replacement report link. Expected output: a readable report '
   'with a known release, period and selection.',
   '1. Open the replacement report from the link in the system register. Check the title and report ID. '
   'Confirm that the session is in the authorized TruePoint workspace and that you are using Viewing mode '
   'for ordinary analysis. Do not use Edit to change filters.',
   '2. Use Power BI’s Reset to default when it is enabled. If it is disabled with “You’re viewing the '
   'author’s default view,” the saved default is already active. Set browser zoom to a normal reading size '
   'and use the report Zoom menu to choose Fit to width; use Fit to page when presenting the whole canvas. '
   'Scroll the report to reach lower visuals. Do not shrink text until a full page fits on a laptop screen.',
   '3. Check both date boxes. Overview’s saved view is January 1–October 31 2026; Compare’s observed default '
   'extends through November 5. Defaults are page-specific. For a cross-page comparison, explicitly set the '
   'same dates on each page instead of assuming synchronization.',
   '4. Choose Scope as All captured products for a portfolio answer. Leave CORE17 clear unless the question '
   'specifically concerns the priority models. Choose the retailer or retailer combination. Read the '
   'coverage sentence above the metrics before interpreting the score.',
   '5. State the answer with its brand, retailer selection, period and metric. For example: “For captured '
   'Kidde observations at the selected retailers during October 2026, the average eligible star rating is '
   '…”. The score does not establish market share, NPS or all-time retailer headline performance.',
   'Acceptance: the cards and coverage sentence reflect the requested scope, and no unexplained chart point '
   'or table row remains selected. If the score looks wrong, clear selections and follow the diagnostic '
   'procedure before changing any data.']),
 ('How data moves through the system',
  ['Retailer pages and authorized provider exports are evidence sources. Supported collection preserves '
   'their original responses or files and records capture time and SHA-256. Native reviews, syndicated '
   'destination observations and provider submission or publication dates remain distinct. No importer '
   'should infer text that a source omitted.',
   'Evidence moves through parsing and schema validation, stable identity resolution, duplicate and revision '
   'checks, product or listing mapping, and quarantine. An accepted review needs source-qualified identity, '
   'product evidence, explicit date basis and an eligible rating. Missing text must follow the source '
   'contract; it is not by itself proof of rating-only status. Required identity, date or rating loss blocks '
   'the affected record or source contract.',
   'An immutable candidate is built against a specific accepted baseline. Its manifest binds the exact '
   'source files, parser outputs, eligible additions, rejected or held records and expected totals. '
   'First-pass import and duplicate replay test idempotence. A changed review with the same ID is a revision '
   'or conflict, not a new review. Never manufacture a new identity to force an addition.',
   'Azure SQL is a separate governed persistence layer. Repository code has explicit writer gates and '
   'review/V2 stages. The local acquisition queue is not the semantic model. The replacement dashboard was '
   'rebuilt from the preserved model-data.json release, so successful SQL ingestion alone does not change '
   'its visuals.',
   'For this release, publication means a separately checked semantic-model change, one Apply, one refresh '
   'where required, a live numerical query, six-page reading-view regression and a saved release record. '
   'Refresh visuals only redraws current model results. It does not scrape retailers or transfer staged '
   'data.',
   'The new reporting feature reads a sealed SQLite mirror of the same 35,465-row dashboard source. It '
   'checks the database hash before every report and opens it read-only. It has no Azure writer, collector '
   'or Power BI update function. A new approved dashboard release requires a new separately sealed reporting '
   'snapshot; changing the file path or a timestamp is not a freshness update.']),
 ('Metrics and interpretation',
  ['Total Ratings is the count of eligible 1–5 star observation records in the selected population, '
   'including records with no written body. Total Reviews counts records whose written body remains nonblank '
   'after whitespace cleanup. A title alone does not turn a rating into a written review. The two counts are '
   'intentionally different.',
   'Rating Score is the sum of eligible star ratings divided by the number of eligible ratings. Four–five '
   'Stars is the number rated 4 or 5 divided by the same eligible-rating denominator. One–two Stars is the '
   'number rated 1 or 2 divided by that denominator. Three-star observations explain why the two percentages '
   'need not sum to 100%. Empty populations have unavailable scores, not zero stars.',
   'The overall score is calculated from the underlying observations. Never average retailer means, monthly '
   'means or rounded card values unless a separately named benchmark explicitly calls for that calculation. '
   'For example, two five-star ratings and eight one-star ratings average 1.80, not the 3.00 mean of two '
   'retailer averages. Display rounding is applied after calculation.',
   'Source Date is the preserved analytical date, with DateBasis recording what it means. A provider '
   'submission timestamp is not automatically a publication date. A capture date is not a review date. '
   'Request an inclusive calendar range with an explicit year; do not silently switch date basis to fill a '
   'period.',
   'ObservationKey is a source-qualified destination identity. A syndicated original review can appear at '
   'multiple retailer destinations. These are destination observations, not necessarily distinct people or '
   'independent experiences. Retain original-review links when known; unresolved crosswalks stay unresolved. '
   'Rating-only aggregates visible on a listing are not individual records and cannot be expanded into '
   'invented reviews.',
   'Themes are keyword signals that can overlap. Chirping and Support may both describe one written review. '
   'Their counts must not be added to estimate a unique total. A theme is not proof of a defect, a '
   'customer-service failure, sentiment or NPS. Read the underlying evidence before presenting an actionable '
   'interpretation.']),
 ('Overview procedure',
  ['Procedure USE02. Owner: dashboard operator. Trigger: portfolio, retailer or trend question. Inputs: '
   'period, product scope and retailer scope. Output: a reconciled Kidde portfolio answer.',
   '1. Set the start and end dates. Choose All captured products for the baseline. Leave CORE17 and Alarm '
   'Class clear for the whole captured Kidde portfolio. The priority subset is available without restricting '
   'all portfolio data to those 17 models.',
   '2. Open Retailer Name. Select a single retailer for its aggregate score, or use multi-select for Home '
   'Depot plus Walmart. For everything except Amazon, select all approved retailers and clear Amazon. Close '
   'the dropdown and inspect the coverage sentence. If a visual has been clicked, select that same point or '
   'row again to clear it before reading the overall cards.',
   '3. Read the cards in this order: Total Ratings, Total Reviews, Rating Score, Four–five Stars, One–two '
   'Stars. The table below exposes retailer components and supports a consistency check. A table row '
   'selection can filter the context; clear it when returning to the full portfolio.',
   '4. Retailer A and Retailer B control the retailer comparison trend. They are distinct from the main '
   'retailer selection. If a line is absent, ensure the chosen retailer intersects the main filter and has '
   'observations in the dates and class selected. Choose Walmart as a comparison side when testing its '
   'trend. A period with no matching data should not be “fixed” with invented points.',
   '5. Use Rating score across all products and selected retailers for the monthly average score. Use Total '
   'ratings by month for volume. A review-volume series is not a score trend. Hover a point for its month '
   'and score; selecting a point can narrow other visuals. Clear it before making a portfolio statement.',
   'Acceptance: main cards, coverage and retailer table use the requested population; the score trend uses '
   'star ratings; visible labels identify products and retailers without relying only on SKUs. Record a '
   'screenshot and conditions for any issue. Reset before handing the report to the next reader.']),
 ('Compare procedure',
  ['Procedure USE03. Owner: analyst. Trigger: Kidde versus one competitor. Inputs: one competitor, shared '
   'dates and retailers, optional category or verified source listings. Output: a fair captured-population '
   'comparison and its written evidence.',
   '1. Open Compare. Kidde is the fixed primary brand. Choose exactly one of First Alert, BRK, X-Sense or '
   'USI. Do not combine competitors into one side. A brand can be selectable yet have no eligible '
   'observations under the remaining conditions.',
   '2. Set identical shared dates, Retailer Name and Alarm Class. Leave product listings clear for a '
   'portfolio comparison. To compare at Home Depot only, select that retailer and keep both brands under '
   'that same filter. Use a retailer combination only when the question calls for it.',
   '3. For a product question, choose an actual Kidde source listing and an actual competitor source '
   'listing. Read the full label, retailer and source identifier. Power Source and Sensor Type filters rely '
   'on verified listing attributes; unknown values remain unavailable. A category match does not establish '
   'edition, safety specification or model equivalence.',
   '4. Read each side’s coverage sentence and all five cards. Unequal counts are expected for partial '
   'captured populations and must remain visible in the supporting evidence. The red Kidde and blue '
   'competitor series remain distinguishable. Compare the same period and avoid equating a tiny perfect '
   'score with superior market performance.',
   '5. Read the latest written example only as an example. Use the blue matching-review button for the '
   'relevant side to open Reviews with that brand, retailer, dates and product context. Check the resulting '
   'coverage label and row population. Browser Back can return to Compare; confirm the filters before '
   'continuing.',
   'Acceptance: the selected competitor is the only competitor; shared conditions agree on both sides; '
   'product filters apply independently; matching-review links preserve context. Where a verified model or '
   'generation pair does not exist, state “Verified equivalence unavailable.” Do not improvise a pair or use '
   'a score adjustment to make the comparison look plausible.']),
 ('Products and model selection procedure',
  ['Procedure USE04. Owner: analyst. Trigger: individual model, priority portfolio, category, power or '
   'sensor question. Inputs: explicit product question and source-verified attributes. Output: a traceable '
   'product population.',
   '1. Open Products and explicitly set the dates and retailer selection. Choose All captured products when '
   'the question covers the portfolio. Choose CORE17 only for the client’s priority model subset. Multiple '
   'chosen models represent their combined captured population, not an average of model averages.',
   '2. Start with Alarm Class for all smoke alarms, all CO alarms or combination alarms. Then narrow by '
   'priority model or actual listing as the page allows. Read product descriptions alongside IDs. Pack sizes '
   'and source variants can share reviews, so different catalog listings do not automatically create '
   'distinct review populations.',
   '3. When selecting power source or sensor type, use only the available verified attribute values. Unknown '
   'is a legitimate state. If a filter removes all observations, clear one condition at a time and read the '
   'coverage label; do not relabel unknown attributes merely to keep a chart populated.',
   '4. For a specific model at a retailer, record the brand, displayed model, source listing ID, retailer, '
   'period and resulting count. Open matching written reviews and inspect several rows for the requested '
   'product. Check that the evidence supports the model attribution rather than just a shared family title.',
   '5. Edition-versus-edition comparisons require an approved mapping supported by manufacturer or source '
   'evidence. No general competitor generation equivalence is currently verified. A top-of-line designation '
   'is also not inferred from price or a search rank. Use a clear unavailable statement and log the missing '
   'mapping for review.',
   'Acceptance: CORE17 is available without limiting all portfolio data; labels are readable; category and '
   'verified attributes filter the intended records; unsupported equivalence remains unavailable. The '
   'reporting skill’s version 1 model condition reads the raw governed Model field. It does not reproduce '
   'all calculated dashboard SKU mappings; use explicit source listings for precise exported product reports '
   'until that adapter is accepted.']),
 ('Customer Voice procedure',
  ['Procedure USE05. Owner: analyst. Trigger: a question about dissatisfaction, customer journey or '
   'controllable issues. Inputs: brand, retailer, period and a theme. Output: an evidence-backed finding '
   'with a proposed action and an explicit limitation.',
   '1. Open Customer Voice. Set the period and retailer context before selecting a theme. Review Chirping, '
   'False alarms, Support, Ease of use and Setup as signals. Multi-select themes uses OR: a review matching '
   'any selected theme is included once. Do not read the combined count as the sum of individual theme '
   'counts.',
   '2. Open the matching written reviews through the page’s review link. Confirm that the chosen theme or '
   'themes and other conditions survived navigation. Select individual rows and read the full text. Include '
   'the title, date, retailer, listing and source identity when verifying a quotation or product claim.',
   '3. Distinguish a product behavior, a support-process complaint, an installation or education issue and a '
   'retailer fulfillment problem using what the review actually says. Do not assign a cause from the keyword '
   'alone. A useful finding names the reported experience, the affected captured population, the evidence '
   'and the uncertainty.',
   '4. Write an action hypothesis: owner, proposed intervention, expected measurable outcome and follow-up '
   'date. For warranty or support complaints, an intervention might be clearer claim instructions or a '
   'support-process review. It is not a promise to the reviewer. Treat safety-related claims as evidence for '
   'the authorized escalation process; do not diagnose product safety from dashboard text.',
   '5. For competitive service benchmarking, inspect available response evidence before claiming how a '
   'competitor resolves issues. Missing response data is unknown, not “no response.” The current dashboard '
   'does not supply a validated social-conversation corpus, operational resolution outcome, NPS survey or '
   'premium-service benchmark. Ritz-Carlton, Lexus or Neiman Marcus are service aspirations, not measured '
   'dashboard comparators.',
   'Acceptance: the finding can be traced to actual reviews, distinguishes controllable hypotheses from '
   'proven causes, and names a practical next action. Reset theme and row selections when finished. Do not '
   'present keyword shares as customer-level dissatisfaction prevalence or NPS.']),
 ('Reviews and evidence reading procedure',
  ['Procedure USE06. Owner: analyst or reviewer. Trigger: opening a matching-review button or validating a '
   'finding. Inputs: a known filter context. Output: the full supporting review and its provenance.',
   '1. Enter Reviews from the relevant Compare, Products or Customer Voice link when investigating a '
   'specific metric. Entering from general navigation may use a different saved state. Read the context '
   'before scanning rows. Compare the brand, retailer, date range, listing and theme against the originating '
   'question.',
   '2. Select a written-review row to show the detail card. Scroll within the detail area to read the whole '
   'body; an excerpt is not the complete review. Confirm title, star rating, source date, product label, '
   'source listing and observation identity. Ratings without bodies remain eligible for rating metrics but '
   'cannot supply written evidence.',
   '3. Use the source URL where available to corroborate an important statement through the supported '
   'retailer interface. A page that now has a different headline count does not invalidate the historical '
   'retained file. Conversely, a retained page does not establish that a live retailer still displays the '
   'review. Keep the capture date and source-date basis separate.',
   '4. Before copying a quotation, preserve its wording and context. Avoid including personal customer '
   'information in a general client report. A missing body stays missing. Do not reconstruct it from another '
   'retailer without a verified identity relationship and the applicable importer rule.',
   '5. If matching-review navigation loses a filter, stop using that route for conclusions. Record the '
   'originating conditions and destination context, clear unrelated selections, and repeat through the same '
   'visible button once. If it still fails, log the issue for the technical owner and use the release-bound '
   'reporting query for numerical verification; do not imply the broken route passed QA.',
   'Acceptance: every finding or sampled quotation has a stable identity and documented conditions; '
   'selected-row text is readable; empty contexts are explained. Finish by clearing the selected row and '
   'resetting the page if handing it over. Preserve quarantined Walmart 423286309 and other held identities '
   'outside routine additions.']),
 ('Insights and business interpretation',
  ['Procedure USE07. Owner: analyst with business reviewer. Trigger: preparing recommendations or a client '
   'discussion. Inputs: a reconciled scope and reviewed evidence. Output: a prioritized insight that the '
   'dashboard can substantiate.',
   'Use Insights to identify candidate themes, changes or opportunities. Set the same dates, retailers and '
   'product conditions used in the originating analysis. Read the page context and check that an insight’s '
   'population is actually represented. A ranked theme can be an investigation starting point without '
   'establishing its business impact.',
   'For each proposed insight, answer five questions in working notes: What did customers report? In which '
   'captured brand, retailer and period? Which reviews support it? What could Kidde control? What action and '
   'measurement would test the improvement? If one of these is unknown, say so. Do not fill a gap with a '
   'generic service recommendation and present it as a data finding.',
   'Compare competitors using the same conditions and one competitor at a time. If the source populations '
   'differ greatly, describe the observed pattern without making a causal brand ranking. A response rate '
   'needs an eligible denominator and reliable response fields. A resolution or “redelivered satisfaction” '
   'claim needs follow-up evidence. Neither can be inferred from the existence of a reply.',
   'Keep the broader customer-experience and leadership NPS discussion separate from the measurement label. '
   'The dashboard can reveal review pain points relevant to satisfaction, but star ratings are not Net '
   'Promoter Score. Social conversations and premium-service examples require their own governed evidence '
   'streams before becoming numerical dashboard measures.',
   'Acceptance: a reader can follow the insight to matching reviews and reproduce the population. '
   'Recommendations identify an accountable owner and a testable outcome. Unsupported strategic questions '
   'enter the gap register with evidence needed and an acceptance test; they are not marked complete simply '
   'because a chart or written recommendation exists.']),
 ('Create a report in minutes',
  ['Procedure RPT01. Owner: authorized analyst. Trigger: a timeframe or filtered reporting request. Inputs: '
   'explicit start and end dates, selected retailers, Kidde alone or Kidde versus one competitor, and any '
   'verified product conditions. Output: a PDF, matching CSV and calculation JSON from the approved '
   'reporting release.',
   'Open https://kidde-intelligence-reporting.truepoint-co-5031.chatgpt.site and choose Continue with '
   'ChatGPT. Use the authorized account. Complete any sign-in code yourself. The page must show Reporting '
   'database ready and release rebuilt-35465-nov11. The imported mirror contains 35,465 observations overall '
   'and 23,068 dated 2026, including destinations outside the default seven-retailer reporting population. '
   'Apply identical filters before comparing dashboard totals.',
   'In ChatGPT or Codex, use the private Kidde Intelligence Reporting plugin in the TruePoint workspace. '
   'This account’s plugin is installed and its status, preview and report-creation tools have been exercised '
   'live. Other authorized users must install or enable that same private plugin and have site access; this '
   'manual does not automatically grant either. If no tools appear, open the workspace plugin directory, '
   'search the exact name, enable it and begin a fresh chat if necessary.',
   'Use this request: “Use Kidde Intelligence Reporting. Check reporting status, preview October 1–31 2026 '
   'for Kidde versus First Alert at Home Depot and Walmart, grouped by brand and retailer, then create the '
   'PDF and CSV.” The tool names are reporting_status, preview_report and create_report. For YTD use January '
   '1 and an explicit end date. Ask for written_only only when rating-only observations should be excluded.',
   'The browser alternative is Build a report: choose Start date and End date, choose Kidde only or one '
   'competitor, tick the required retailers, press Preview metrics, inspect the result and press Create PDF '
   'and CSV. Open Download PDF, Download CSV or Calculation record. The tested October Kidde plus First '
   'Alert Home Depot and Walmart population is 934 ratings and 581 written reviews. Each brand-retailer '
   'score uses its own denominator.',
   'The reporting tools also accept governed product_classes, models, listings, themes, written_only and up '
   'to two group_by dimensions. Available dimensions are brand, retailer, month, product and category; '
   'product grouping requires retailer context. Use genuine source listing IDs. Unsupported conditions, '
   'arbitrary SQL and score overrides are rejected. Do not invent model equivalence.',
   'Read the PDF before delivery. Check dates, selected population, release and metric definitions. The '
   'private download requires the same signed-in identity that created the report; another user cannot '
   'retrieve it merely by knowing the URL. Report creation does not send email, change source data, scrape a '
   'retailer or update Power BI.',
   'The cloud service reads a sealed mirror, not live production SQL. It omits source review bodies and '
   'reviewer names while retaining ratings, identities, listing metadata, dates/date basis and existing '
   'theme flags. For full written evidence use the dashboard Reviews page or retained evidence. The local '
   'Kidde Reporting skill remains available for an evidence-index and hash-manifest bundle when that fuller '
   'audit package is needed.']),
 ('Weekly data operations procedure',
  ['Procedure DATA01. Owner: authorized technical operator. Trigger: Monday 07:00 America/Chicago or a '
   'supervised manual run. Output: original provider responses, hashes, schema audits and explicit '
   'dispositions. This workflow never writes accepted SQL data, changes Power BI or refreshes the reporting '
   'mirror.',
   'Open '
   'https://github.com/Alex-Cunningham/Kidde-intelligence-hub-/actions/workflows/kidde-provider-weekly.yml. '
   'Choose Kidde prepaid provider capture and Run workflow on main. Leave Collect off for validation only. '
   'Enable Collect for a bounded prepaid capture. Choose all or a single provider route. A scheduled job may '
   'start later than 07:00 because GitHub schedules are not guaranteed execution times.',
   'The active scheduled workflow is .github/workflows/kidde-provider-weekly.yml and its isolated code is '
   'tools/provider_runtime. It uses the existing API.SH Lowe’s and Best Buy clients and Scavio Home Depot '
   'client. Each run requests only page one for one exact retained listing per enabled route. This pilot '
   'scope is not all products, a full weekly delta or complete retailer coverage. Home Depot’s provider sort '
   'is photoreview and is not chronological.',
   'API.SH and Scavio credentials are encrypted GitHub Actions secrets named KIDDE_APISH_EVALUATION_KEY and '
   'KIDDE_SCAVIO_EVALUATION_KEY. Their transfer to this private repository was explicitly approved. Values '
   'must never appear in code, documentation, logs or artifacts. Only authorized repository administrators '
   'should manage access. BlueCart and RedCircle were deactivated November 5 and remain inactive; do not '
   'reactivate them or start recurring billing as a troubleshooting step.',
   'The existing shared Mac credit ledger reserved 40 prepaid units for API.SH and 40 for Scavio before '
   'cloud use. The private weekly-provider-state branch permanently records each cloud dispatch before '
   'network activity using an atomic compare-and-swap update. This subdivides those existing reservations; '
   'it does not create more credits. Failed or uncertain attempts remain counted. No automatic refund, '
   'budget reset, top-up, subscription renewal or overage is permitted.',
   'This finite allocation expires November 30 2026 at 00:00 UTC. API.SH’s observed key expiry is December '
   '4; Scavio is set to cancel with access through December 3. The earlier allocation expiry is intentional. '
   'After expiry the workflow must stop until the technical operator verifies current balances and '
   'reconciles the shared ledger, and the release owner authorizes any new allowance. Never edit expiry '
   'dates or recreate the state branch to make a blocked run green.',
   'Open the run and expand the first red step. Download the kidde-provider-RUN-ATTEMPT artifact. Read '
   'provider_run_report.json and each route’s evaluation-01.json, session.json and response-01.json. Compare '
   'every response hash to its audit. GitHub keeps artifacts for 30 days, so archive originals and hashes in '
   'approved evidence storage before expiry. The control state contains only dispatch and credit metadata, '
   'not review bodies.',
   'Cloud pilot 43266759995 passed all 37 provider regression tests and returned HTTP 200 for Lowe’s 10 '
   'records, Best Buy 20 and Home Depot 30. Of these 60 captured records, 55 carry 2026 dates. The provider '
   'responses reported 1, 1 and 2 credits respectively. All three schemas passed. No record was added to '
   'accepted data. The job is red because the full scope remains partial or unqualified; a red run is not '
   'proof of zero usable evidence.',
   'Walmart is skipped under retained LISTING_PROVENANCE_MISSING. The account’s canceled BlueCart route is '
   'not used as a fallback. Best Buy still needs identity crosswalk, own-product and syndication checks; '
   'Lowe’s must retain UUID and legacy IDs plus source/product evidence; Scavio Home Depot identity and '
   'destination attribution must be qualified. A successful provider response does not clear these holds or '
   'authorize promotion.',
   'The legacy .github/workflows/kidde-weekly-collection.yml remains manual only; its schedule was removed '
   'to avoid duplicate requests. Its original cloud HTTP 403 and human-check holds remain. Its 52 regression '
   'tests still pass. Amazon, Target and Kidde.com are not automated by the prepaid pilot, and the held '
   'Walmart route is not operational.',
   'For HTTP 401, 402, 403, 429, redirects, server errors, missing charges or uncertain outcomes, stop the '
   'affected provider account. Schema failures hold their route. A dispatching record with no verified '
   'result blocks subsequent calls on that provider. Do not use Run again to clear it. Preserve the artifact '
   'and have the technical operator reconcile provider usage and the recorded request; never blindly replay '
   'an uncertain request.',
   'Candidate creation and publication are separate gates. Qualify source IDs, dates, product attribution, '
   'syndication, duplicate/revision treatment and held conflicts against the accepted baseline. Run the '
   'importer and replay checks, seal a new immutable candidate and use the current release approval process. '
   'Accepted totals and the reporting snapshot remain unchanged until that separate process passes.']),
 ('Evidence identity and exception handling',
  ['Procedure DATA02. Owner: technical operator. Trigger: every new source file or browser batch. Inputs: '
   'immutable raw evidence and its importer contract. Output: additions, duplicates, revisions, quarantines '
   'and a reconciliation that accounts for every input row.',
   'Preserve each original file byte-for-byte. Record source, capture timestamp, original filename, SHA-256, '
   'report job or listing identifier, scope and dates. Store raw files in the approved evidence location '
   'with restricted access. Do not commit review bodies, cookies, access tokens or export credentials to '
   'GitHub merely because the repository is private.',
   'Verify required fields against the source contract: stable review identity and namespace, '
   'product/listing identity, explicit usable date and date basis, rating and brand/retailer attribution. '
   'Response fields remain distinct from review text. Optional omissions stay null or missing under the '
   'contract. Missing text is not reconstructed. Stop on required-field loss, material schema drift, '
   'unexpected pagination or access challenges.',
   'Classify identities before counting additions. Same identity and same normalized content is a duplicate. '
   'Same identity with changed rating, date, product or body is a revision or content conflict requiring the '
   'established update rule. Preserve both versions and their hashes; do not create an artificial suffix to '
   'count the change twice. Source mapping ambiguity is not resolved by a plausible title alone.',
   'Keep unresolved records quarantined with source file, identity, conflicting values, reason, reviewer, '
   'time and required evidence for release. Walmart review 423286309 remains protected by its existing '
   'quarantine. Target destination UUIDs and original provider numeric IDs are not interchangeable without '
   'the approved destination-only or crosswalk treatment. A record-level conflict does not justify a global '
   'acquisition block unless the shared contract itself is unsafe.',
   'Reconcile exported rows into accepted duplicates, eligible new observations, held revisions, quarantines '
   'and exclusions. These categories must account for every input row and retain overlap rules. Run the '
   'importer once against the fixed baseline, then replay exactly: zero new creates and zero new conflicts '
   'are the target. Any changed input or baseline requires a new preflight and manifest.']),
 ('Candidate approval publication and rollback',
  ['Procedure REL01. Owner: technical owner and release approver. Trigger: a verified candidate is ready for '
   'the internal replacement dashboard. Inputs: baseline manifest, immutable additions, transport, expected '
   'totals, rollback artifact and applicable authorization. Output: a verified live release plus a matching '
   'reporting snapshot.',
   '1. Confirm that the candidate’s baseline equals the actual live model. Reconcile overall, 2026, brand, '
   'retailer and month totals, written counts, score numerators and denominators. Verify the protected '
   'native snapshot is unchanged and all held identities are excluded. Run relevant importer, duplicate '
   'replay and transport tests. Save the exact append byte count and SHA-256.',
   '2. Preserve a known-good PBIX/model definition and source snapshot. Confirm the replacement report/model '
   'IDs before editing. Review the current write authorization and holds; a general schedule or a successful '
   'test is not authority to bypass them. Production Azure SQL and the client-facing original report are '
   'separate targets.',
   '3. Apply the exact approved model change once using the supported Power BI interface. Record the action '
   'timestamp. Submit a semantic refresh only when required and authorized. Wait for a determinate result. '
   'If the tab disconnects, inspect saved/live state before retrying; never assume a failed browser response '
   'means Apply failed.',
   '4. Independently query live counts and five KPIs under acceptance filters. Confirm expected exact totals '
   'and compare side populations. Open all six pages in normal reading view. Test retailer combinations, '
   'product and category filters, theme OR navigation, matching-review buttons, selected-row text and reset. '
   'Capture screenshots and save pass/fail evidence. Do not publish a completion claim from preview alone.',
   '5. Only after acceptance, seal a new reporting database from the same approved source and compare its '
   'outputs against live scenarios. Update the release register and reporting pointer together. Retain the '
   'previous sealed version and report artifacts. Never overwrite a snapshot or silently merge staging into '
   'it.',
   'Rollback: stop further changes, identify the last verified replacement release and confirm its hashes. '
   'Obtain any required restore authority, restore only that known-good target, refresh once if required and '
   'repeat numerical plus six-page checks. If rollback status is uncertain, keep the incident open and do '
   'not replay either append blindly.']),
 ('Six page acceptance checklist',
  ['Procedure QA01. Owner: operator, reviewed by the technical operator. Trigger: every model, report '
   'definition, navigation or theme change. Inputs: fixed release and expected calculations. Output: an '
   'evidence-backed acceptance record with each scenario passed, failed or blocked.',
   'Overview: test all approved retailers, Home Depot only, Walmart only, Amazon only, Target only, Home '
   'Depot plus Walmart and all except Amazon. Check the cards, coverage sentence, monthly score, volume '
   'chart and retailer table. Test Retailer A/B choices against the main selection. Confirm an expected zero '
   'population does not show a model error or invented score.',
   'Compare: select First Alert, BRK, X-Sense and USI one at a time. Verify Kidde remains fixed, shared '
   'retailer/date/category filters affect both sides, independent listing filters isolate each product and '
   'red/blue lines remain readable. Test each blue matching-review button and compare the resulting written '
   'population with the originating card.',
   'Products: test all captured products, CORE17 subset, individual and multiple available models, smoke, CO '
   'and combo classes, and supported power/sensor values. Verify full product labels, dropdown width, clear '
   'action and unavailable mapping states. Do not require nonexistent competitor equivalence to pass as an '
   'invented comparison.',
   'Customer Voice: test each theme, two-theme OR, written-review navigation, all other filters, clear and '
   'reset. Reviews: test default entry, filtered entry from all relevant pages, row selection, full-body '
   'scroll, source metadata and returning to the source page. Insights: verify the context, evidence '
   'navigation and expected empty states without unsupported business claims.',
   'On every page: check navigation, reading-view scale, clipped text, whitespace, tab order where '
   'available, dates, visible filter context and Reset to default. Clear table/chart selections before '
   'testing the next case. Enter a future date or a known empty combination for a legitimate no-data test; '
   'restore the saved dates afterward.',
   'Record report/model/release IDs, test time, conditions, expected and actual results, screenshots, issue '
   'severity, owner and retest outcome. The November 11 baseline archive records 70 numerical scenarios with '
   '350 metric comparisons and no mismatch; it is historical evidence, not automatic acceptance of future '
   'changes.']),
 ('When the dashboard is offline or wrong',
  ['Procedure INC01. Owner: the technical operator. Trigger: blank visuals, unavailable report, incorrect '
   'totals, broken links or an unresponsive editor. Output: a classified incident and verified recovery, or '
   'a precise escalation without destructive changes.',
   'First preserve the incident: capture time, report URL and ID, user-visible error, account/workspace, '
   'page, filters, last known-good release and last action. Note whether Apply or refresh was submitted. '
   'Exclude credentials, tokens and customer details from screenshots or tickets. Pause writers affecting '
   'the incident while inspecting uncertain state.',
   'If only one visual is blank, clear selected points and rows, check dates, brand, category, retailer and '
   'listing intersections, then reset to default. A zero matching population is not an outage. Compare its '
   'count against a release-bound reporting query. If rows exist but the visual remains blank, inspect its '
   'bindings, measures and interaction settings in a controlled authoring session; retest the same '
   'conditions after the fix.',
   'If the whole report is unavailable, confirm the authorized account, workspace and replacement report '
   'link. Try one normal browser reload. Distinguish access denial, expired session, browser extension '
   'disconnection and a Power BI service error. A browser reload is not a data refresh. Do not grant broader '
   'access, change licensing or alter capacity to make the error disappear.',
   'If the editor hangs after Apply, do not submit Apply again. Retain the report tab, use a fresh supported '
   'model session and verify the saved partition and live counts. If a transaction or refresh is still '
   'running, wait for its result and record it. If the result cannot be established, escalate the uncertain '
   'outcome rather than rerun it.',
   'If an error mentions LargeModelMovedAcrossRegions or capacity/region migration, treat it as the original '
   'regional-incident class. Do not disable large-model storage, move capacity, change encryption or delete '
   'the model. Escalate to the authorized tenant administrator/Microsoft support with the sanitized error '
   'and correlation details.',
   'Close the incident only after the same failed scenario passes, baseline numbers reconcile and affected '
   'pages pass regression. Log cause, repair, evidence, time restored and a preventive procedure change. A '
   'workaround with an unresolved defect stays open.']),
 ('When collection or reporting fails',
  ['Procedure INC02. Owner: the technical operator and the source operator. Trigger: blocked retailer, '
   'provider contract change, hash failure or reporting mismatch. Output: preserved checkpoint and a safe, '
   'source-specific next action.',
   'At CAPTCHA, Press and hold, Robot or human, authentication challenge, access denied, rate limit or a '
   'persistent unavailable page, stop that source. Have an authorized person handle the gate through the '
   'normal interface and leave actual product or review content visible. A “go” reply alone is not proof the '
   'page cleared. Do not rotate identities, use hidden endpoints or invoke an alternate parser to bypass an '
   'access control.',
   'For a transient failure that the source contract allows retrying, use the existing recorded checkpoint '
   'and deliberate retry policy. Preserve completed evidence and do not reset offsets or budgets. When '
   'pagination stalls, excludes reviews or changes its identity/schema behavior, stop at the last verified '
   'page and classify coverage as partial. A listing aggregate is not a substitute for missing review rows.',
   'For a reporting seal mismatch, do not edit the manifest to match the file. Recompare the source SHA-256 '
   'and approved release register, preserve the suspicious file and restore a separate verified copy. For a '
   'missing snapshot, fix the configured path to an approved file; never fall back silently to the '
   'acquisition queue or an older export.',
   'For a dashboard/report discrepancy, make dates, retailers, brand, product and written-only conditions '
   'identical. Check selected chart points, theme OR semantics, source date basis, release IDs, raw Model '
   'versus calculated SKU mapping and excluded destinations. Compare integer counts and star sums before '
   'rounded scores. The mixed-benchmark November 11 PDF should differ from governed review averages; do not '
   'use its manual values to “repair” the database.',
   'A required-field loss, same-ID conflict or material schema drift goes to quarantine or source-level hold '
   'according to scope. Continue independent valid work only where the contract remains safe. Record the '
   'exact blocker, evidence already captured, affected source/record, owner and acceptance test for '
   'resumption. Do not broaden a record-specific problem into an unnecessary global block.',
   'For the prepaid provider workflow, inspect provider-credit-state.json on weekly-provider-state and the '
   'matching run artifact. Never delete dispatching attempts or reset the ledger. A failed state update '
   'blocks HTTP before dispatch; an uncertain provider response stays charged against the allowance. '
   'Credentials are not a remedy for source identity or product attribution failures.']),
 ('Access backups and separation of duties',
  ['the technical operator needs authorized access to the replacement report, semantic-model authoring if '
   'assigned, the SharePoint guide and evidence library, the private GitHub repository and the approved '
   'operational environment. These assignments are not verified simply because his name is in this manual. '
   'Do not use shared personal credentials or place passwords in a document, prompt, screenshot or GitHub '
   'secret value visible to readers.',
   'Before a handoff, test access with the operator’s own account. He must open the report, read the guide, '
   'locate the last release, run a read-only report and find the incident procedure. An administrator '
   'manages permission changes and any service identity. Chris’s client access is outside this task; do not '
   'send invitations or report links to him without a separate instruction.',
   'Keep three layers separate: raw evidence, immutable accepted releases and generated reports. Backups '
   'must include source hashes, release manifests, PBIX/TMDL definitions, acceptance results, code version '
   'and reporting snapshot. A backup stored only on the project lead’s Mac does not meet independent '
   'operation. Move verified copies into the approved restricted team location during deployment, with '
   'access and retention confirmed by the account owner.',
   'Proposed operating retention until the organization sets a formal policy: preserve all accepted release '
   'manifests and source provenance; retain generated operational job artifacts at least through the next '
   'accepted cycle and incident review. The prepared GitHub readiness workflow requests 30-day artifact '
   'retention, which is not a permanent evidence archive. Do not delete raw files or old accepted releases '
   'under this recommendation.',
   'Use GitHub for reviewed code, target specifications without secrets, tests and workflow definitions. '
   'Keep review bodies, customer data, provider exports, SQLite snapshots and credentials in approved '
   'restricted storage. The repository was observed as private on November 12; private status does not '
   'itself authorize uploading every local file.',
   'A routine operator may preview, generate reports and inspect evidence. Production persistence, release '
   'promotion, access changes and infrastructure recovery follow their own controls. A fully unattended '
   'collection-to-publication job is not implemented or approved. The intended resilient system automates '
   'deterministic checks and makes human decisions explicit.']),
 ('Handoff training and recurring checks',
  ['Procedure OPS01. Owner: the technical operator. Trigger: first handoff, staff change or material system '
   'change. Inputs: this guide, authorized access and the current release. Output: a backup operator who '
   'demonstrates the work without the project lead directing the clicks.',
   'Training exercise: start from the replacement report link, identify the live release and set '
   'January–October 2026. Obtain Kidde Home Depot plus Walmart results, then exclude Amazon. Compare Kidde '
   'versus First Alert at one retailer, open each matching-review route and verify the brand/context. Select '
   'a CORE17 model, read a full review and clear the selections. Apply two Customer Voice themes and explain '
   'their OR behavior.',
   'Reporting exercise: request an October PDF for Kidde and First Alert at Home Depot and Walmart. Confirm '
   'the snapshot release, inspect the PDF and audit bundle, reproduce one retailer cell and explain why the '
   'overall result is not the mean of rounded retailer averages. Test a no-data population and explain why '
   'its score is unavailable. Do not change any rating to make the test pass.',
   'Recovery exercise: given a simulated blank visual, diagnose a filter intersection before escalating. '
   'Given an uncertain Apply, describe how to verify saved/live state without resubmission. Given a CAPTCHA, '
   'preserve the source checkpoint and identify the human handoff. Given a seal mismatch, reject the report '
   'rather than edit the manifest.',
   'At each analysis session, verify report identity, dates, retailer scope and coverage. Before every '
   'release, run candidate reconciliation, relevant tests, live numerical checks and six-page regression. At '
   'each approved weekly cycle, inspect source exceptions, schema changes, replay results, checkpoint '
   'completeness and the current release pointer. Each month, review stale targets, access, backup '
   'restoration and the gap register.',
   'Record the operator, date, exercises attempted, expected versus actual results and unresolved issues. '
   'Mark the handoff accepted only after all exercises pass from written steps. the operator’s independent '
   'exercise is not yet completed; this is an explicit acceptance gate, not a documentation placeholder. '
   'Revise the procedure where he needs undocumented help.']),
 ('System register and engineering commands',
  ['Historical build-host workspace root W is '
   '/Users/millicenthillson/.codex/.chatgpt-projects/g-p-6a73d6b24a188191b0f2e100d5891892. Historical '
   'repository root R is /Users/millicenthillson/Documents/Kidde Intelligence Hub. Treat synced sources '
   'under W/sources as read-only. Do not bulk-commit the repository’s unrelated modified or untracked files.',
   'Replacement report: '
   'https://app.powerbi.com/groups/me/reports/b4918716-5cb3-4644-bacd-a541bd3f8935/55df9ec20035a054cd3d?experience=power-bi. '
   'Private code repository: https://github.com/Alex-Cunningham/Kidde-intelligence-hub-. This manual’s '
   'SharePoint document retains the user-provided document identity. The shared reporting entry point is '
   'https://kidde-intelligence-reporting.truepoint-co-5031.chatgpt.site and the Kidde Intelligence Reporting '
   'plugin. The local skill remains an alternative for audit bundles.',
   'Release evidence: W/outputs/dashboard-parity-nov11/REBUILD_STATUS.json, source-contract.json, '
   'saved-report-definition.json, live-numerical-acceptance.json, acceptance-expectations.json, '
   'saved-layout-acceptance.json, ACCEPTANCE_REPORT.txt and Kidde-Rebuilt-Dashboard.pbix. The PBIX SHA-256 '
   'is 75bbad56e6542b80900e3f7921e951da6cb4677a9e9d69c899cd7872944b4d74.',
   'Reporting source: W/outputs/kidde-recovery-delivery/model-data.json. Its SHA-256 is '
   'baedb952479a36e52b5517e90193509fc3cd1bacad6b377776bc96ac2c3e6186. New reporting artifacts are under '
   'W/outputs/operating-system-nov12. The database is data/rebuilt-nov11.sqlite3 with its adjacent manifest; '
   'it is a sealed mirror, not the acquisition campaign database.',
   'Technical report command: use the Python path in the installed skill’s references/local-config.json, '
   'followed by scripts/report_engine.py report --snapshot SNAPSHOT --request CONDITIONS_JSON --output '
   'NEW_DIRECTORY. Pass arguments as separate safely quoted values. The skill contains a complete example '
   'request. For MCP use report_mcp.py over stdio with KIDDE_REPORT_SNAPSHOT and KIDDE_REPORT_OUTPUT_ROOT; '
   'local dependency paths are in the configuration reference. No port is exposed by default.',
   'Weekly engineering commands remain in R/docs/weekly_operator_runbook.md: start --spec, bind-processors, '
   'record-browser, process-source, preflight-source, authorize-stage, register-v2-preflight and '
   'power-bi-handoff. Read each command’s current help and generated exact stage payload. Never substitute a '
   'historical write command from chat. Azure connectivity testing uses scripts/test_database_connection.py '
   'read-only; never place a token in the SOP or a command log.',
   'Provider code and tests: tools/provider_runtime. Active schedule: '
   '.github/workflows/kidde-provider-weekly.yml. Persistent dispatch metadata: weekly-provider-state branch, '
   'provider-credit-state.json. Original shared financial reservation receipt: '
   'W/outputs/operating-system-nov12/provider-escrow-receipt.json. Cloud pilot: '
   'https://github.com/Alex-Cunningham/Kidde-intelligence-hub-/actions/runs/43266759995. Do not modify the '
   'control branch manually during a run.']),
 ('Implementation register and next build gates',
  ['Deployed: private reporting at https://kidde-intelligence-reporting.truepoint-co-5031.chatgpt.site; '
   'authenticated Kidde Intelligence Reporting plugin; status, preview, PDF/CSV/JSON creation and private '
   'download routes; the exact approved release mirror with 355 verified import batches. The source JSON '
   'SHA-256 is baedb952479a36e52b5517e90193509fc3cd1bacad6b377776bc96ac2c3e6186.',
   'Deployed: private prepaid provider workflow, Monday schedule, three exact pilot listing bindings, '
   'encrypted credentials and durable dispatch escrow. The legacy browser schedule is removed; manual '
   'diagnosis and its access holds remain. Existing application code is preserved in isolated runtimes. '
   'Reporting source backup remains under tools/reporting_service; Sites is its publication authority.',
   'Verified: 37 provider tests and 52 existing weekly tests pass. The provider cloud pilot preserved 60 '
   'records and valid schemas, reporting four credits used. These are observations, not 60 additions. The '
   'accepted reporting release remains unchanged at 35,465 overall and 23,068 dated 2026; Kidde’s '
   'seven-retailer 2026 population remains 15,337 ratings and 12,256 written reviews.',
   'Remaining acquisition gates: qualify the three observed provider routes for accepted ingestion, expand '
   'exact product coverage beyond the three pilot listings, resolve Walmart’s provenance hold, and establish '
   'supported unattended Target, Amazon and Kidde.com routes. Target’s former provider is canceled. No '
   'complete-market or fully unattended end-to-end claim is warranted.',
   'Pending integration: governed candidates must be converted into a new immutable approved reporting '
   'release, reconciled against the accepted prefix and quarantines, then published and checked live. The '
   'hosted mirror currently pins one sealed release. It does not silently ingest GitHub artifacts or read '
   'live SQL.',
   'Pending acceptance: an independent authorized team member must complete the dashboard, report and '
   'incident exercises from this guide. Ownership stays under the existing account; no named backup is '
   'required. No production SQL or accepted Power BI changes were made by this deployment.']),
 ('Reference guidance and document control',
  ['E-Myth systems guidance: https://www.emyth.com/inside/5-steps-for-documenting-systems and '
   'https://www.emyth.com/inside/three-steps-to-systemize-your-business. The procedure structure here '
   'applies accountability, repeatability and measured improvement to this project. It does not reproduce '
   'proprietary book text.',
   'GitHub workflow syntax: '
   'https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-syntax. Security guidance: '
   'https://docs.github.com/en/actions/reference/security/secure-use. Review schedules, least privilege, '
   'dependency pinning, environments and secrets against current official documentation before activation. A '
   'scheduled run can be delayed and must not imply a guaranteed collection time.',
   'OpenAI custom MCP guidance: https://developers.openai.com/api/docs/guides/custom-mcp-server. Local '
   'skills, local stdio servers and shared authenticated ChatGPT connections are distinct deployment '
   'arrangements. Workspace permissions and an actual hosted service must be verified before telling users '
   'the web integration is available.',
   'Project evidence takes precedence for current counts and implementation status: the replacement release '
   'archive, preserved source JSON, existing importer and weekly contracts, current hold records and the '
   'newly generated test results. Older acquisition handoffs describe historical stages and must not '
   'override the current release or a later user instruction.',
   'Version 1.2 updated November 12 2026 after the prepaid provider cloud pilot. Team-wide roles and '
   'existing ownership remain unchanged. The revision records exact run controls, finite allowance, account '
   'expiry, current evidence and remaining qualification gaps.',
   'Completion standard: dashboard use and report generation are reproducible; every metric has a defined '
   'population and release; evidence and accepted data remain separate; failures have safe recovery steps; '
   'another authorized operator can demonstrate the work. Reporting is live. Unattended source acquisition '
   'and candidate-to-release publication remain blocked or pending until their own acceptance tests pass.'])]
