# Monday browser QA — Service and Connections

## Power BI Service: existing report only

Authenticated as Alex Cunningham in the TruePoint account, My workspace. The open [Kidde Intelligence Hub report](https://app.powerbi.com/groups/me/reports/57ec01ef-2927-4a0e-a22c-6b3a0fc5c5ed/ded770bb6f9b4f348162?experience=power-bi) has **seven pages and 578 captured reviews**, last refreshed **September 17, 2026**. It is not the local six-page, 4,450-review V2 candidate. All seven page surfaces rendered. The accompanying Kidde Intelligence East US semantic model exposes 35 tables in Viewing mode and an Import refresh from September17. No model refresh, report edit, save, publication or upload occurred.

Tests: product30CUD10 yields16 reviews, median4.5, 62.5% positive and37.5% negative sentiment, one source. Empty January2018 yields blank review/rating/share cards with a no-evidence message; the catalog SKU card remains44. Lowe's-only yields59 captured reviews and one source with blank Kidde-only average. These are older-model display results, not reconciled local V2 metrics. Initial selections were restored:578 count,3.98 Kidde average,3sources; no shared definition was changed.

Observed issues: reporting-period text clips at46% fit-to-page; generic phrases such as “because” and “actually” appear as priority language; catalog SKU count remains populated in an empty review period and needs scope explanation. Customer Voice displays342 while Overview displays578; their denominator/filter equivalence is unproven. Review Evidence page renders, but routed drillthrough context and before/after September2024 are not certified. No issue in the older shared report was silently fixed under this QA-only authorization. Screenshots and DOM snapshots are private under `data/raw/monday_browser_qa_2026-10-03/`; their hashes are bound in the receipt. The snapshot filenames walmart.txt/png were generated before settled selection was read; the authoritative option state and screenshot show Lowe's US, as recorded in the receipt.

## Connections composition: displayed entries, not canonical reviews

All-date total is now **56,848 reviews**, plus7,625 questions,64,473 content entries. The Jan1,2024–Oct3,2026 Reviews filter gives **15,507 entries**. Read-only retailer filters reconcile exactly:

| Retailer | Primary-period displayed entries |
|---|---:|
| Home Depot US | 9,788 |
| Walmart | 4,312 |
| Canadian Tire CA | 969 |
| Home Depot Canada | 427 |
| StaplesCA | 8 |
| Target | 2 |
| BestBuy | 1 |
| Sam's Club | 0 |
| Total | 15,507 |

These counts use the UI Date Range field; underlying timestamp and timezone remain unproven. Product scope includes alarms, ladders, extinguishers and adapters. No whole-population rating breakdown is exposed in the inspected controls; Advanced is text-search help. No stable per-card Review ID or canonical original is established, so newly qualified review identities remain zero. The larger display does not revise the909 retained destination observations or unresolved original identities.

## August diagnostic

| Retailer | Trusted benchmark | Connections UI Date Range | Retained report publish filter | CSV submission month |
|---|---:|---:|---:|---:|
| Home Depot US |358|352|358|353|
| Walmart |109|116|115|114|
| Home Depot Canada |9|9|9|9|
| Canadian Tire |outside roster|37|34|37|
| Target |0|0|unavailable|unavailable|
| Total for these observed network surfaces |not comparable|514|516|513|

The four nonzero UI retailer cells sum514; no residual remains for the other displayed retailer options, and Target independently shows0. Home Depot is six below its benchmark, Walmart seven above, and Canada numerically matches. The three benchmark network retailers total476, versus477 in the UI; this net difference of one masks opposing retailer differences and does not prove compatible coverage. Amazon482, CostcoUS4/CA10 and Kidde.com19 are separate benchmark components absent from this network roster. No combined covered total or percentage is asserted. Original benchmark991, star subtotal990 and product subtotal989 remain unchanged.

This resolves a composition question and narrows the source-date investigation. It does not resolve source identity, underlying date semantics or the export-recipient gate. No emailed report was generated.
