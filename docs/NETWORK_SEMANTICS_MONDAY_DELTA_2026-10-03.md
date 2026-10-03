# Network semantics and Monday evidence delta — 2026-10-03

## Human review package

`exports/Bazaarvoice_technical_questions_274808.docx` is a visually verified one-page question sheet. `exports/Bazaarvoice_email_draft_274808.txt` is the accompanying short email draft. Neither was sent. Questions cover identity and syndication joins, four date fields and chronology anomalies, analytical date recommendations, Connections count grain, August UI 514/export 516 differences, and supported original/destination fields. No larger export was requested.

## Material evidence changes

Official model-specific Kidde documentation resolves both remaining P4010ACLEDSCO-2 physical class questions as combination smoke/CO. All eight earlier class conflicts now have supporting physical-model evidence; source-to-model approvals remain zero. First Alert SMCO110V-AC sensor detail is supported at model level, but SKU 1046791 evidence cannot approve candidate 1046790 pack equivalence. Historical generation cutover dates remain unknown. See `docs/MONDAY_COMPETITOR_EVIDENCE_DELTA_2026-10-03.md`.

The separate moderation sensitivity compares 4,450 all-status native reviews with 4,270 Approved reviews. Removing 179 Rejected and one Pending raises the average from 2.7191 to 2.7429. The later-minus-earlier gap changes from −0.5577 to −0.5519 stars. All 13 lexical concept-share changes are under 0.8 percentage points. No default population changed. See `docs/MONDAY_MODERATION_SENSITIVITY_2026-10-03.md`.

## Independent hostile QA and deployment gates

Independent raw-CSV recomputation verifies native counts and rating sums (12,100 all-status; 11,712 Approved), period/month reconciliation and zero network rows in sensitivity. Power BI CanonicalReview uses DISTINCTCOUNT(canonical_review_key); ReviewDestination uses a separate destination-observation measure. NativeDate uses UI Posted; NetworkDate retains a separate CSV Submission axis. That axis does not establish a governed original-consumer analytical date. The report readme disclaims a combined 5,359 KPI.

Deployment v5 remains HUMAN_REQUIRED, with zero network rows authorized for Azure and zero newly approved canonical rows. Approval templates remain false and tied to exact target/hash/baseline; deployment runners retain write and connected-target guards. Pilot completion does not satisfy these gates. No Power BI rendering, Azure connection, production write, publication or mapping approval occurred in this task.

## Monday demo insert

After the existing native overview, show the moderation composition (4,270 Approved/179 Rejected/1 Pending), then the separate sensitivity comparison: the descriptive rating decline survives Approved-only filtering. Label period views UI Posted proxy; do not infer causal effects or public-visible coverage. Explain the newly evidenced smoke/CO product classes while leaving review joins unapproved. Present pilot 274808 as an acquisition validation milestone with unresolved identity/date/count semantics, not additional Review Volume. Use the question sheet for the next human review.

Preserve the 4,450 native client-period canonical population and the separate 909 destination observations. Network Review Submission Date is not governed as original submission time. Windows runtime QA remains external; no repeated access request was made.

## Exact next human action

Review the one-page Bazaarvoice question sheet and email draft for accuracy and choose whether to authorize sending them to a named Bazaarvoice technical contact. No outreach follows automatically. Product joins and generation dates require their own evidence review; they are not approved by this package.

Verification: **578 tests passed**, including four new moderation-sensitivity checks. The initial sandbox run could not save one existing mock receipt; the permitted offline rerun passed.
