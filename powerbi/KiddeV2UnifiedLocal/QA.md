# Kidde V2 local report: offline acceptance evidence

This is an **offline candidate**, not a rendered or approved client report. `KiddeV2UnifiedLocal.pbip` contains six pages and 80 visual definitions. `VISUAL_INVENTORY.json` lists every visual, its fields and position, and marks actual visual inspection false. The sealed source manifest is `7bb90d8ec1a51ead3b6a9f4f7f772d25c982e84e091153e70f96354c966ebce0`.

The primary headline measure counts **4,450 distinct native source review candidates**, not all-source unique customers. The native source cohort was selected by a Jan 2024–present submission-date filter and includes 4,270 Approved, 179 Rejected, and 1 Pending. Charts use the UI-displayed **Posted** date; equivalence to submission date is unverified. The native ratings sum to 12,100, producing an average of **2.7191**. All 33 observed monthly buckets reconcile to row-level counts, averages, and star shares; October 2026 is explicitly unobserved/null in the saved trend, not zero.

The descriptive native UI Posted-date comparison is:

| Period | Distinct reviews | Average rating | 1–2 stars | 4–5 stars |
| --- | ---: | ---: | ---: | ---: |
| Jan 1–Aug 31, 2024 | 1,355 | 3.1070 | 618 / 1,355 = 45.61% | 713 / 1,355 = 52.62% |
| Sep 1, 2024–present | 3,095 | 2.5493 | 1,850 / 3,095 = 59.77% | 1,163 / 3,095 = 37.58% |

The network fact has **909 distinct destination observations** with no approved canonical links to native reviews. It is shown with separate CSV Submission Date, volume, retailer and rating measures. The report never adds 909 to 4,450 as unique reviews. The 4,470 pre-2024 native archive reviews are excluded from the default period. The separate Walmart slice has 345 retained observations but is excluded and has no proven complete history. Amazon row-level history is unavailable, other retailer history is unverified, and the Connections display count is not ingested review volume.

| Internal-review gate | Status | Evidence or next check |
| --- | --- | --- |
| Power BI actually renders | Unverified | Open the local PBIP in Windows Power BI Desktop. |
| Every page visually inspected | Unverified | Inspect all six pages and 80 visuals after refresh. |
| Main slicers work | Unverified | Test synchronized native filters and separate network filters. |
| Trend chart works | Unverified | Test native monthly selector, date range, labels and blank October. |
| Jan 2024–present works | Unverified | Source and date table cover it; confirm Desktop default/filter behavior. |
| Sep 1 2024 comparison works | Unverified | Four source metrics reconcile offline; confirm visual/filter behavior. |
| Rating math reconciles | Passed offline | Native sum 12,100/4,450; 33 monthly buckets and period shares reconcile. |
| Review volume uses distinct canonical reviews | Passed for primary native scope | Measure counts 4,450 distinct native candidate keys; all-source canonical count is unknown. |
| Drillthrough works | Unverified | Candidate fields are configured; test each matching source visual in Desktop. |
| Source limitations explicit | Passed offline | Visible report notes disclose archive, network, Amazon, Walmart, other sources and Connections count. |
| Native/network double-counting prevented | Passed offline | Separate facts, dates and measures; no combined review-volume KPI. |
| No broken visuals | Unverified | Schema and static geometry pass; render, refresh and clipping remain untested. |
| No unexplained percentages | Passed offline | Star-share denominator is labeled rated native reviews; metric format switches to 0.0%. |
| No misleading zeros | Passed offline | Empty ratio denominator stays blank; unknown coverage stays null; zero star share applies only to nonempty selections. |

**Gate-evidence completion: 6/14 = 42.86%.** This is a fraction of gates with offline evidence, not a probability of readiness. Eight gates require Power BI Desktop interaction. There is no QA PDF because no supported Windows Power BI Desktop runtime was available on this Mac. No production, cloud, or client report change was made.

The Power Query import uses UTF-8 (`Encoding=65001`), explicitly strips any UTF-8 byte-order mark from promoted headers, converts empty strings to null, types rating/counts as integers and analytical dates as dates. Mixed-format source provenance flags (`0` and `False`) remain text and are not used in KPI measures. `Selected Metric Value` has a dynamic format definition: star shares are percentages, average rating has two decimals, and volume is an integer. These definitions passed static checks but still require Desktop refresh confirmation.

The next action is to open the local PBIP in Windows Power BI Desktop, refresh its local `CSVRoot`, inspect every visual against `VISUAL_INVENTORY.json`, test slicers/trend/drillthrough, export a local QA PDF, and record the resulting screenshots and defects. Publication and production writes remain separate human approval gates.

Relevant Microsoft references: [PBIP projects](https://learn.microsoft.com/en-us/power-bi/developer/projects/projects-overview), [CSV import](https://learn.microsoft.com/en-us/powerquery-m/csv-document), [column-name transform](https://learn.microsoft.com/en-us/powerquery-m/table-transformcolumnnames).

## Autonomous readiness revision

The current build has six pages and 80 visuals; no seventh local page exists. The older seven-page Service report is a separate baseline. Average Rating is the saved metric default and DAX fallback. Metric and comparison selectors are single-select and synchronized across Review Performance and Product Comparison. The monthly trend now has a comparison series and explicit month sorting. Parameterized chart fields include the field-parameter expansion metadata. Brand/Retailer/Class are raw source attributes; native retailer has only one value, and Model/Generation remain unavailable pending approved joins. Moderation status now synchronizes across all six pages; default remains all statuses. Customer Voice carries the source Review ID to prevent identical displayed review text collapsing into one row. Review Explorer binds the individual brand/class/status/period fields for drillthrough, not the field parameter itself.

All 92 project/report JSON schema checks pass. Structural auditing found 121 valid field references and no overlapping or out-of-bounds visual rectangles. This does not execute TMDL, DAX, Power Query, field-parameter expansion or drillthrough; refresh/render/interaction testing remains required. Native monthly buckets still use the explicitly disclosed UI Posted proxy, so the requested verified submission-date workflow is not claimed complete. Network date semantics are frozen unresolved, and provider clarification is deferred. See `docs/MONDAY_RUNTIME_QA_RUNBOOK_2026-10-03.md` for the exact runtime cases.
