# V2 source-product identity candidates — 2026-10-03

The reproducible, hash-bound receipt is `exports/v2_product_source_candidates_2026-10-03.json`, built by `scripts/build_v2_product_source_candidates.py`. It is a **review proposal only**: zero V2 model/SKU mappings, review links, or production writes are approved. It binds the existing unapproved 259-model proposal, 567-row Bazaarvoice catalog, both immutable native UI product-enrichment runs, and the unified source-product/UPC candidate files. It contains source-product metadata and counts, not review text or reviewer data.

| Source-product result | Distinct Product IDs |
| --- | ---: |
| Unique exact brand + typed model-code match to a Tier 1 candidate, without proposal or source-catalog class conflict | 160 |
| Exact Tier 1 code, but source-catalog category conflicts with candidate class | 8 |
| Exact code, but existing candidate requires review | 20 |
| Exact code, existing conflict blocked | 1 |
| Typed model number, no exact brand + code candidate | 78 |
| No typed model number | 54 |
| **Total source-scoped Bazaarvoice Product IDs** | **321** |

The 4,450 current native observations have 182 Product IDs; the 4,470 pre-2024 archive observations have 214. Seventy-five Product IDs occur in both, producing 321 distinct IDs. The 160 strongest *candidates* represent 98 distinct proposed model keys; multiple source Product IDs may nominate one model. A fresh source-catalog cross-check exposed eight disagreements that the older proposal did not flag: four catalog CO Alarms against Smoke/Combo candidate classes, one catalog Smoke Alarm against Combo, and three catalog Combination Alarms against Smoke/CO-only. Those eight stay in review. Exact text equality does not prove historical effective period, variant/pack membership, generation, or review join eligibility. Each of the 321 receipt rows has `v2_mapping_approved=false` and `review_identity_link_inferred=false`.

The existing proposal's `Kidde|RGCUDR-RW` model remains **BLOCKED** because its V1 class is Carbon Monoxide Alarm while source claims describe a smoke + CO combination alarm. The source catalog has Product ID and typed Model Number `RGCUDR-RW`; the August-deck spelling `RGUCDR-RW` has no catalog or proposed-model exact match. [Kidde's own product page](https://www.kidde.com/products/smart/ring-smart-smoke-co-alarm-aa-battery-powered) independently identifies `RGCUDR-RW` as a Ring Smart Smoke + CO Alarm. This supports the existence and combination-alarm description of that code; it does **not** authorize silently correcting the August source, changing the V1 class, or approving the V2 mapping. The source owner must resolve the code and class conflict.

The unified model retains 182 native and 143 destination-scoped network source-product rows, all without model or generation assignments. Its 98 exact UPC-token candidate edges cover 85 tokens, 65 native source-product keys, and 92 network keys. Eleven UPC tokens have multiplicity; only 41 edge rows are isolated one-to-one even at the whole product graph level. A UPC match is product evidence only. No native/network review identity or syndication origin is inferred, and network keys must remain scoped to their destination.

To reproduce the receipt locally, run `PYTHONDONTWRITEBYTECODE=1 .venv/bin/python scripts/build_v2_product_source_candidates.py`; the focused checks are `PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m unittest tests.test_v2_product_source_candidates`. The build fails closed if the existing proposal changes approval state, an observed Product ID loses its catalog row, UPC candidates gain review identity semantics, or unified source products acquire model/generation assignments. Review the new input hashes and counts before accepting a regenerated receipt.
