# Authorized network pilot 274808 — result

The single authorized pilot was submitted once, generated, delivered to kiddeteam@truepointagency.com at 2026-10-03 21:24 UTC, and retrieved through the authenticated TruePoint shared mailbox. Report: **Kidde V2 authorized identity pilot August 2026**. Filter: **Content publish date, August 1–31, 2026**; CSV; no schedule; 2,000-row safety cap. No larger export was submitted. Reviewer display names and responder portal usernames were excluded.

Original file: `data/raw/network_pilot_274808_2026-10-03/Bazaarvoice_Kidde_V2_authorized_identity_pilot_August_2026_2026_10_03_21_24.csv`. Original size 341,612 bytes. SHA-256: **bee68840b6002b5e663b73a8b7ba0ac8f9be6fec844c7304bd245665acaee177**. Raw bytes, mailbox/browser provenance and hashes remain in ignored local storage; no review IDs/text are in the aggregate receipts or Git commit.

## Eleven requested validation results

1. **Retrieval:** verified delivery in the authorized KiddeTeam mailbox; downloaded the report link. No forwarding or additional destination was used.
2. **Preservation:** original bytes copied unchanged and SHA-256 sealed, with report/batch/browser provenance.
3. **Schema:** exactly 15 selected fields. 516 rows, under the cap. Review/destination/product IDs, product names, submission/moderation dates, ratings and UPC are populated. EAN exists on 101 rows. Titles are blank on 365 rows and review text on four. Source response timestamps parse as unzoned `YYYY-MM-DD HH:MM:SS`.
4. **Stable original ID:** Review ID is present and consistent with earlier retained exports on all 516 rows. This supports stability of the observed source identifier. No separate original/syndication identifier is exposed; its global canonical meaning is unproven.
5. **Native comparison:** exact ID-string intersection with the 4,450 native source identities is zero. Native source identities are preserved; no production canonical approval is inferred.
6. **Native/network overlap:** genuine canonical overlap remains unknown. Zero cross-namespace string intersection cannot prove zero syndicated overlap. No text-only deduplication was used.
7. **Multiple destinations:** no repeated Review ID string across destinations in this pilot. This does not prove one original cannot appear at several retailers under different IDs.
8. **Grain:** 516 distinct destination/Review ID pairs, zero duplicate pair rows. All 516 already occur in the retained 909-observation dataset. Every shared destination/product/date/rating/title/text field matches exactly. New destination observations: **0**. New canonical reviews proven: **0**. There are 476 distinct response IDs, one populated response per matching row and 40 rows without response evidence. Response evidence does not increase review counts.
9. **Analytical dates:** Review Submission Date is parseable and may be retained as a source-labelled date for provisional analysis, but cannot yet be governed as the original canonical submission date. It ranges July 28–September 4, 2026: 508 August, seven July and one September. All first-moderated dates are in August. Five moderation dates precede submission and three response timestamps precede review submission; the issue sets may overlap and must not be summed. Publication timestamps and timezone are absent. Date-field equivalence remains unproven.
10. **Connections reconciliation:** freshly rechecked August UI Date Range shows 514 entries. Pilot publish-filter rows total 516. By destination, pilot versus retained same-day UI counts: Home Depot 358 vs352 (+6), Walmart 115 vs116 (−1), Home Depot Canada9 vs9 (0), Canadian Tire34 vs37 (−3). Net+2 is a diagnostic difference, not two identified missing records. Pilot August-submission subset508 differs from the broader retained909 dataset's August-submission513; those are different sampling scopes. No record-level UI match is possible without stable UI IDs. The 991 benchmark remains unreconciled.
11. **Decision:** **HOLD_SOURCE_CHRONOLOGY_REVIEW**. Do not expand acquisition or count these rows as additional canonical reviews. A materially larger export is not authorized and has not been requested or executed.

## What changed

The recipient approval gate is satisfied for this pilot and its delivery/retrieval are complete. Source identifier stability is now corroborated by a fresh, independently generated export, with zero field disagreements. All15 fields are validated. The pilot isolates the 508-versus513 subset distinction and adds response chronology checks. It does not resolve original identity or date semantics.

Offline validator and synthetic regression tests were prepared while generation ran. Independent audit: `exports/network_pilot_274808_independent_audit_2026-10-03.json`. Validator receipt: `exports/august_network_274808_validation_v4_2026-10-03.json`. Earlier validator receipts are development diagnostics; v4 is the final data result. Final suite evidence is recorded in the shared handoff.

## Next evidence required

Obtain a Bazaarvoice/source-owner definition of the network Review ID namespace and original/syndication identity, the Connections UI date filter, export publish filter and timezone, and explanations for the five moderation-before-submission and three response-before-submission cases. Request original-ID/source-site fields if supported. This is an evidence requirement, not authorization to contact anyone or run larger exports. No additional pilot recipient approval is needed.

Production Azure, Power BI publication, product mappings and other cloud destinations remain unchanged and unauthorized. The saved local V2 report, demo and Windows QA checklist are preserved.
