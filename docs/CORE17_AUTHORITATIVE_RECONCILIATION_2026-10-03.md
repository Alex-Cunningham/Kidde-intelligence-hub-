# Authoritative CORE17 reconciliation — 2026-10-03

Claire’s 27 August CORE SKUs roster is confirmed by Alex as client priority authority. It proves membership, order, intended model spelling and description; it does not approve any review-to-model/SKU join. Alex’s separate `21007582 / i5000 / Smoke` approval is recorded for physical-class annotation only. i5000 is non-CORE. The prior packet remains a historical snapshot; the new decision ledger supersedes its pending class status only.

## Coverage matrix

Identity states below apply to attribution of the retained 4,450 native and 4,470 archive cohorts. Existing V1 SKU/listing keys are retained as context, not erased or promoted into approved V2 bridges. “Potential” counts are candidate source observations, never added Review Volume. Current listing availability has not been live rechecked. Snapshot-linked sites and additional discovery leads are distinct. Manufacturer listings exist in the retained snapshot for all 17; external-retailer SKU-linked listings cover five models across Home Depot, Walmart and eBay. A listing is not proof of review coverage.

| # | Line / authoritative model | Roster class | Existing V1 SKU key | Native governed / potential | Archive governed / potential | Snapshot-linked sites / additional leads | Attribution / issue |
|---|---|---|---|---:|---:|---|---|
| 1 | DETECT / **20SDR** | Smoke Alarm | 2 | 0 / 54 | 0 / 0 | Home Depot US, Kidde.com, Walmart | IDENTITY_CANDIDATE; variant unproved |
| 2 | DETECT / **20SD10** | Smoke Alarm | 6 | 0 / 102 | 0 / 0 | Home Depot US, Kidde.com, eBay US; additional leads: Walmart | IDENTITY_CANDIDATE; variant unproved |
| 3 | DETECT / **20SD10-V** | Smoke Alarm | 7 | 0 / 51 | 0 / 0 | Kidde.com | IDENTITY_CANDIDATE; variant unproved |
| 4 | DETECT / **20SAR** | Smoke Alarm | 3 | 0 / 84 | 0 / 0 | Home Depot US, Kidde.com | IDENTITY_CANDIDATE; variant unproved |
| 5 | DETECT / **20SA10** | Smoke Alarm | 4 | 0 / 94 | 0 / 0 | Home Depot US, Kidde.com, Walmart | IDENTITY_CANDIDATE; variant unproved |
| 6 | DETECT / **30CUDR** | Smoke + CO Combo | 46 | 0 / 51 | 0 / 0 | Kidde.com | IDENTITY_CANDIDATE; class conflict; variant unproved |
| 7 | DETECT / **30CUDR-V** | Smoke + CO Combo | 47 | 0 / 49 | 0 / 0 | Kidde.com | IDENTITY_CANDIDATE; class conflict; variant unproved |
| 8 | DETECT / **30CUAR** | Smoke + CO Combo | 58 | 0 / 56 | 0 / 0 | Kidde.com | IDENTITY_CANDIDATE; class conflict; variant unproved |
| 9 | DETECT / **30CUAR-V** | Smoke + CO Combo | 59 | 0 / 59 | 0 / 0 | Kidde.com | IDENTITY_CANDIDATE; class conflict; variant unproved |
| 10 | DETECT / **30CUA10** | Smoke + CO Combo | 56 | 0 / 67 | 0 / 0 | Kidde.com | IDENTITY_CANDIDATE; class conflict; variant unproved |
| 11 | DETECT / **30CUA10-V** | Smoke + CO Combo | 57 | 0 / 63 | 0 / 0 | Home Depot US, Kidde.com, eBay US | IDENTITY_CANDIDATE; variant unproved |
| 12 | Smart / **P4010ACSCO-WF** | Smoke + CO Combo | 165 | 0 / 68 | 0 / 66 | Kidde.com | IDENTITY_CANDIDATE; class conflict; variant unproved |
| 13 | Smart / **P4010ACSCOAQ-WF** | Smoke + CO Combo | 166 | 0 / 40 | 0 / 54 | Kidde.com | IDENTITY_CANDIDATE; class conflict; variant unproved |
| 14 | DETECT with Ring / **RGSAR-RW** | Smoke Alarm | 10 | 0 / 30 | 0 / 0 | Kidde.com | IDENTITY_CANDIDATE; variant unproved |
| 15 | DETECT with Ring / **RGSDR-RW** | Smoke Alarm | 159 | 0 / 42 | 0 / 0 | Kidde.com | IDENTITY_CANDIDATE; variant unproved |
| 16 | DETECT with Ring / **RGCUAR-RW** | Smoke + CO Combo | 160 | 0 / 28 | 0 / 0 | Kidde.com | IDENTITY_CANDIDATE; class conflict; variant unproved |
| 17 | DETECT with Ring / **RGCUDR-RW** | Smoke + CO Combo | 161 | 0 / 38 | 0 / 0 | Kidde.com | BLOCKED_CONFLICT; class conflict; variant unproved |

All 17 are CORE_CONFIRMED. “Fully understood” requires identity, reviewed variant/pack and source attribution to be resolved; none meets that definition. The mutually exclusive primary attribution states are 16 IDENTITY_CANDIDATE and one BLOCKED_CONFLICT. All have some native candidate evidence. Candidate and blocked counts do not negate the roster authority.

## What each model is tied to

### 1. 20SDR

Smoke Alarm, AA Battery Powered

CORE_CONFIRMED. Proposed model key `Kidde|20SDR`; approved V2 model key unknown. Existing V1 keys: `[{'product_sku_id': 2, 'product_id': 2, 'model_number': '20SDR'}]`. Native/archive candidate source Product IDs: `20SDR`. Exact-code evidence is a nomination, not approval.

- Catalog evidence: [20SDR](https://www.kidde.com/products/detect/smoke-alarm-aa-battery-powered); observed brand Kidde, category Smoke Alarms, Product Family `20SDR,20SDR`. UPC candidates: 047871314478, 047871314485, 047871329229, 047871329236; EAN: unknown; MPN candidates: 21031447, 21031448, 21032922, 21032923. No token-to-pack or historical-period mapping is approved.
- Existing snapshot listing: [Kidde.com / 20SDR](https://www.kidde.com/products/smoke-alarms/smoke-alarm-aa-battery-powered); legacy mapping `confirmed`; last seen 2026-08-18T03:23:32.287000. No native review bridge inferred.
- Existing snapshot listing: [Walmart / item ID not recorded](https://www.walmart.com/ip/Kidde-Battery-Operated-Photoelectric-Smoke-Detector-Alarm-5-inch-Batteries-Included/5113175916); legacy mapping `confirmed`; last seen 2026-08-30T00:34:54.389000. No native review bridge inferred.
- Existing snapshot listing: [Home Depot US / 328119793](https://www.homedepot.com/p/328119793); legacy mapping `confirmed`; last seen 2026-09-01T02:42:46.454000. No native review bridge inferred.
- Variant/pack: NEEDS_REVIEW. Retailer candidate identifiers, source hashes and all provenance references are retained in the JSON. No known historical effective date is inferred.

### 2. 20SD10

Smoke Alarm, 10-Year Battery Powered

CORE_CONFIRMED. Proposed model key `Kidde|20SD10`; approved V2 model key unknown. Existing V1 keys: `[{'product_sku_id': 6, 'product_id': 6, 'model_number': '20SD10'}]`. Native/archive candidate source Product IDs: `20SD10`. Exact-code evidence is a nomination, not approval.

- Catalog evidence: [20SD10](https://www.kidde.com/products/detect/smoke-alarm-10-year-battery-powered); observed brand Kidde, category Smoke Alarms, Product Family `20SD10,20SD10`. UPC candidates: 047871314669, 047871314683, 047871329205, 047871329212, 047871331703; EAN: unknown; MPN candidates: 21031466, 21031468, 21032920, 21032921, 21033170. No token-to-pack or historical-period mapping is approved.
- Existing snapshot listing: [Kidde.com / 20SD10](https://www.kidde.com/products/smoke-alarms/smoke-alarm-10-year-battery-powered); legacy mapping `confirmed`; last seen 2026-08-18T03:23:27.976000. No native review bridge inferred.
- Existing snapshot listing: [Home Depot US / item ID not recorded](https://www.homedepot.com/p/328119795); legacy mapping `confirmed`; last seen 2026-08-22T22:40:00. No native review bridge inferred.
- Existing snapshot listing: [eBay US / item ID not recorded](https://www.ebay.com/itm/137273988500); legacy mapping `confirmed`; last seen 2026-08-23T02:10:00. No native review bridge inferred.
- Existing snapshot listing: [eBay US / item ID not recorded](https://www.ebay.com/itm/306976928173); legacy mapping `confirmed`; last seen 2026-08-23T02:10:00. No native review bridge inferred.
- Variant/pack: NEEDS_REVIEW. Retailer candidate identifiers, source hashes and all provenance references are retained in the JSON. No known historical effective date is inferred.

### 3. 20SD10-V

Smoke Alarm, 10-Year Battery Powered and Voice Alerts

CORE_CONFIRMED. Proposed model key `Kidde|20SD10-V`; approved V2 model key unknown. Existing V1 keys: `[{'product_sku_id': 7, 'product_id': 7, 'model_number': '20SD10-V'}]`. Native/archive candidate source Product IDs: `20SD10-V`. Exact-code evidence is a nomination, not approval.

- Catalog evidence: [20SD10-V](https://www.kidde.com/products/detect/smoke-alarm-10-year-battery-powered-and-voice-alerts); observed brand Kidde, category Smoke Alarms, Product Family `20SD10-V,20SD10-V`. UPC candidates: 047871330652, 047871330676; EAN: unknown; MPN candidates: 21033065, 21033067. No token-to-pack or historical-period mapping is approved.
- Existing snapshot listing: [Kidde.com / 20SD10-V](https://www.kidde.com/products/smoke-alarms/smoke-alarm-10-year-battery-powered-and-voice-alerts); legacy mapping `confirmed`; last seen 2026-08-18T03:23:30.182000. No native review bridge inferred.
- Variant/pack: NEEDS_REVIEW. Retailer candidate identifiers, source hashes and all provenance references are retained in the JSON. No known historical effective date is inferred.

### 4. 20SAR

Hardwired with AA Backup Battery

CORE_CONFIRMED. Proposed model key `Kidde|20SAR`; approved V2 model key unknown. Existing V1 keys: `[{'product_sku_id': 3, 'product_id': 3, 'model_number': '20SAR'}]`. Native/archive candidate source Product IDs: `20SAR`. Exact-code evidence is a nomination, not approval.

- Catalog evidence: [20SAR](https://www.kidde.com/products/detect/smoke-alarm-hardwired-with-aa-backup-battery); observed brand Kidde, category Smoke Alarms, Product Family `20SAR,20SAR`. UPC candidates: 047871314829, 047871328277, 047871329199; EAN: unknown; MPN candidates: 21031482, 21032827, 21032919. No token-to-pack or historical-period mapping is approved.
- Existing snapshot listing: [Kidde.com / 20SAR](https://www.kidde.com/products/smoke-alarms/smoke-alarm-hardwired-with-aa-backup-battery); legacy mapping `confirmed`; last seen 2026-08-18T03:23:38.515000. No native review bridge inferred.
- Existing snapshot listing: [Home Depot US / 328175210](https://www.homedepot.com/p/328175210); legacy mapping `confirmed`; last seen 2026-09-01T02:42:46.454000. No native review bridge inferred.
- Variant/pack: NEEDS_REVIEW. Retailer candidate identifiers, source hashes and all provenance references are retained in the JSON. No known historical effective date is inferred.

### 5. 20SA10

Smoke Alarm, Hardwired with 10-Year Backup Battery

CORE_CONFIRMED. Proposed model key `Kidde|20SA10`; approved V2 model key unknown. Existing V1 keys: `[{'product_sku_id': 4, 'product_id': 4, 'model_number': '20SA10'}]`. Native/archive candidate source Product IDs: `20SA10`. Exact-code evidence is a nomination, not approval.

- Catalog evidence: [20SA10](https://www.kidde.com/products/detect/smoke-alarm-hardwired-with-10-year-backup-battery); observed brand Kidde, category Smoke Alarms, Product Family `20SA10,20SA10`. UPC candidates: 00047871329182, 047871315567, 047871329182; EAN: unknown; MPN candidates: 21031556, 21032918. No token-to-pack or historical-period mapping is approved.
- Existing snapshot listing: [Kidde.com / 20SA10](https://www.kidde.com/products/smoke-alarms/smoke-alarm-hardwired-with-10-year-backup-battery); legacy mapping `confirmed`; last seen 2026-08-18T03:23:34.376000. No native review bridge inferred.
- Existing snapshot listing: [Home Depot US / 328175220](https://www.homedepot.com/p/328175220); legacy mapping `confirmed`; last seen 2026-08-22T22:42:00. No native review bridge inferred.
- Existing snapshot listing: [Walmart / item ID not recorded](https://www.walmart.com/ip/Kidde-Hardwired-Photoelectric-Smoke-Detector-Alarm-10-Year-Lithium-Sealed-Battery-Backup/5113283032); legacy mapping `confirmed`; last seen 2026-08-30T00:34:54.385000. No native review bridge inferred.
- Variant/pack: NEEDS_REVIEW. Retailer candidate identifiers, source hashes and all provenance references are retained in the JSON. No known historical effective date is inferred.

### 6. 30CUDR

Combo Smoke + CO Alarm, AA Battery Powered

CORE_CONFIRMED. Proposed model key `Kidde|30CUDR`; approved V2 model key unknown. Existing V1 keys: `[{'product_sku_id': 46, 'product_id': 46, 'model_number': '30CUDR'}]`. Native/archive candidate source Product IDs: `30CUDR`. Exact-code evidence is a nomination, not approval.

- Catalog evidence: [30CUDR](https://www.kidde.com/products/detect/aa-battery-powered-combo-alarm); observed brand Kidde, category Combination Alarms, Product Family `30CUDR,30CUDR`. UPC candidates: 047871315024, 047871329267; EAN: unknown; MPN candidates: 21031502, 21032926. No token-to-pack or historical-period mapping is approved.
- Existing snapshot listing: [Kidde.com / 30CUDR](https://www.kidde.com/products/combo-alarms/aa-battery-powered-combo-alarm); legacy mapping `confirmed`; last seen 2026-08-18T02:40:30.776000. No native review bridge inferred.
- Conflict: existing candidate product classification disagrees with typed catalog/roster class. Preserve observed labels and propose a reviewed correction separately from source identity.
- Variant/pack: NEEDS_REVIEW. Retailer candidate identifiers, source hashes and all provenance references are retained in the JSON. No known historical effective date is inferred.

### 7. 30CUDR-V

Combo Smoke + CO Alarm, AA Battery Powered with Voice Alerts

CORE_CONFIRMED. Proposed model key `Kidde|30CUDR-V`; approved V2 model key unknown. Existing V1 keys: `[{'product_sku_id': 47, 'product_id': 47, 'model_number': '30CUDR-V'}]`. Native/archive candidate source Product IDs: `30CUDR-V`. Exact-code evidence is a nomination, not approval.

- Catalog evidence: [30CUDR-V](https://www.kidde.com/products/detect/aa-battery-powered-combo-alarm-with-voice-alerts); observed brand Kidde, category Combination Alarms, Product Family `30CUDR-V,30CUDR-V`. UPC candidates: 047871327775, 047871329274; EAN: unknown; MPN candidates: 21032777, 21032927. No token-to-pack or historical-period mapping is approved.
- Existing snapshot listing: [Kidde.com / 30CUDR-V](https://www.kidde.com/products/combo-alarms/aa-battery-powered-combo-alarm-with-voice-alerts); legacy mapping `confirmed`; last seen 2026-08-18T02:40:32.932000. No native review bridge inferred.
- Conflict: existing candidate product classification disagrees with typed catalog/roster class. Preserve observed labels and propose a reviewed correction separately from source identity.
- Variant/pack: NEEDS_REVIEW. Retailer candidate identifiers, source hashes and all provenance references are retained in the JSON. No known historical effective date is inferred.

### 8. 30CUAR

Combo Smoke + CO Alarm, Hardwired with AA Backup Battery

CORE_CONFIRMED. Proposed model key `Kidde|30CUAR`; approved V2 model key unknown. Existing V1 keys: `[{'product_sku_id': 58, 'product_id': 58, 'model_number': '30CUAR'}]`. Native/archive candidate source Product IDs: `30CUAR`. Exact-code evidence is a nomination, not approval.

- Catalog evidence: [30CUAR](https://www.kidde.com/products/detect/hardwired-combo-alarm-with-aa-backup-battery); observed brand Kidde, category Combination Alarms, Product Family `30CUAR,30CUAR`. UPC candidates: 047871315291, 047871329243; EAN: unknown; MPN candidates: 21031529, 21032924. No token-to-pack or historical-period mapping is approved.
- Existing snapshot listing: [Kidde.com / 30CUAR](https://www.kidde.com/products/combo-alarms/hardwired-combo-alarm-with-aa-backup-battery); legacy mapping `confirmed`; last seen 2026-08-18T02:40:55.973000. No native review bridge inferred.
- Conflict: existing candidate product classification disagrees with typed catalog/roster class. Preserve observed labels and propose a reviewed correction separately from source identity.
- Variant/pack: NEEDS_REVIEW. Retailer candidate identifiers, source hashes and all provenance references are retained in the JSON. No known historical effective date is inferred.

### 9. 30CUAR-V

Combo Smoke + CO Alarm, Hardwired with AA Backup Battery and Voice Alerts

CORE_CONFIRMED. Proposed model key `Kidde|30CUAR-V`; approved V2 model key unknown. Existing V1 keys: `[{'product_sku_id': 59, 'product_id': 59, 'model_number': '30CUAR-V'}]`. Native/archive candidate source Product IDs: `30CUAR-V`. Exact-code evidence is a nomination, not approval.

- Catalog evidence: [30CUAR-V](https://www.kidde.com/products/detect/hardwired-combo-alarm-with-aa-backup-battery-and-voice-alerts); observed brand Kidde, category Combination Alarms, Product Family `30CUAR-V,30CUAR-V`. UPC candidates: 047871327812; EAN: unknown; MPN candidates: 21032781. No token-to-pack or historical-period mapping is approved.
- Existing snapshot listing: [Kidde.com / 30CUAR-V](https://www.kidde.com/products/combo-alarms/hardwired-combo-alarm-with-aa-backup-battery-and-voice-alerts); legacy mapping `confirmed`; last seen 2026-08-18T02:40:58.038000. No native review bridge inferred.
- Conflict: existing candidate product classification disagrees with typed catalog/roster class. Preserve observed labels and propose a reviewed correction separately from source identity.
- Variant/pack: NEEDS_REVIEW. Retailer candidate identifiers, source hashes and all provenance references are retained in the JSON. No known historical effective date is inferred.

### 10. 30CUA10

Combo Smoke + CO Alarm, Hardwired with 10-Year Backup Battery

CORE_CONFIRMED. Proposed model key `Kidde|30CUA10`; approved V2 model key unknown. Existing V1 keys: `[{'product_sku_id': 56, 'product_id': 56, 'model_number': '30CUA10'}]`. Native/archive candidate source Product IDs: `30CUA10`. Exact-code evidence is a nomination, not approval.

- Catalog evidence: [30CUA10](https://www.kidde.com/products/detect/hardwired-combo-alarm-with-10-year-backup-battery); observed brand Kidde, category Combination Alarms, Product Family `30CUA10,30CUA10`. UPC candidates: 047871315444; EAN: unknown; MPN candidates: 21031544. No token-to-pack or historical-period mapping is approved.
- Existing snapshot listing: [Kidde.com / 30CUA10](https://www.kidde.com/products/combo-alarms/hardwired-combo-alarm-with-10-year-backup-battery); legacy mapping `confirmed`; last seen 2026-08-18T02:40:51.762000. No native review bridge inferred.
- Conflict: existing candidate product classification disagrees with typed catalog/roster class. Preserve observed labels and propose a reviewed correction separately from source identity.
- Variant/pack: NEEDS_REVIEW. Retailer candidate identifiers, source hashes and all provenance references are retained in the JSON. No known historical effective date is inferred.

### 11. 30CUA10-V

Combo Smoke + CO Alarm, Hardwired with 10-Year Backup Battery and Voice Alerts

CORE_CONFIRMED. Proposed model key `Kidde|30CUA10-V`; approved V2 model key unknown. Existing V1 keys: `[{'product_sku_id': 57, 'product_id': 57, 'model_number': '30CUA10-V'}]`. Native/archive candidate source Product IDs: `30CUA10-V`. Exact-code evidence is a nomination, not approval.

- Catalog evidence: [30CUA10-V](https://www.kidde.com/products/detect/hardwired-combo-alarm-with-10-year-backup-battery-and-voice-alerts); observed brand Kidde, category Combination Alarms, Product Family `30CUA10-V,30CUA10-V`. UPC candidates: 047871327836; EAN: unknown; MPN candidates: 21032783. No token-to-pack or historical-period mapping is approved.
- Existing snapshot listing: [Kidde.com / 30CUA10-V](https://www.kidde.com/products/combo-alarms/hardwired-combo-alarm-with-10-year-backup-battery-and-voice-alerts); legacy mapping `confirmed`; last seen 2026-08-18T02:40:53.820000. No native review bridge inferred.
- Existing snapshot listing: [Home Depot US / item ID not recorded](https://www.homedepot.com/p/328175574); legacy mapping `confirmed`; last seen 2026-08-22T22:51:00. No native review bridge inferred.
- Existing snapshot listing: [eBay US / item ID not recorded](https://www.ebay.com/itm/357294492138); legacy mapping `confirmed`; last seen 2026-08-23T02:10:00. No native review bridge inferred.
- Variant/pack: NEEDS_REVIEW. Retailer candidate identifiers, source hashes and all provenance references are retained in the JSON. No known historical effective date is inferred.

### 12. P4010ACSCO-WF

Smoke + Carbon Monoxide Alarm with smart features

CORE_CONFIRMED. Proposed model key `Kidde|P4010ACSCO-WF`; approved V2 model key unknown. Existing V1 keys: `[{'product_sku_id': 165, 'product_id': 165, 'model_number': 'P4010ACSCO-WF'}]`. Native/archive candidate source Product IDs: `P4010ACSCO-WF`. Exact-code evidence is a nomination, not approval.

- Catalog evidence: [P4010ACSCO-WF](https://www.kidde.com/products/smart/smoke-and-carbon-monoxide-alarm-with-smart-features); observed brand Kidde, category Combination Alarms, Product Family `P4010ACSCO-WF,P4010ACSCO-WF`. UPC candidates: 047871310425, 047871314256; EAN: unknown; MPN candidates: unknown. No token-to-pack or historical-period mapping is approved.
- Existing snapshot listing: [Kidde.com / P4010ACSCO-WF](https://www.kidde.com/products/smart/smoke-and-carbon-monoxide-alarm-with-smart-features); legacy mapping `confirmed`; last seen 2026-08-18T03:20:31.941000. No native review bridge inferred.
- Conflict: existing candidate product classification disagrees with typed catalog/roster class. Preserve observed labels and propose a reviewed correction separately from source identity.
- Variant/pack: NEEDS_REVIEW. Retailer candidate identifiers, source hashes and all provenance references are retained in the JSON. No known historical effective date is inferred.

### 13. P4010ACSCOAQ-WF

Smoke + Carbon Monoxide Alarm with Indoor Air Quality Monitor

CORE_CONFIRMED. Proposed model key `Kidde|P4010ACSCOAQ-WF`; approved V2 model key unknown. Existing V1 keys: `[{'product_sku_id': 166, 'product_id': 166, 'model_number': 'P4010ACSCOAQ-WF'}]`. Native/archive candidate source Product IDs: `P4010ACSCOAQ-WF`. Exact-code evidence is a nomination, not approval.

- Catalog evidence: [P4010ACSCOAQ-WF](https://www.kidde.com/products/smart/smoke-carbon-monoxide-alarm-with-indoor-air-quality-monitor); observed brand Kidde, category Smoke Alarms, Product Family `P4010ACSCOAQ-WF,P4010ACSCOAQ-WF`. UPC candidates: 047871308439, 047871314263; EAN: unknown; MPN candidates: unknown. No token-to-pack or historical-period mapping is approved.
- Existing snapshot listing: [Kidde.com / P4010ACSCOAQ-WF](https://www.kidde.com/products/smart/smoke-carbon-monoxide-alarm-with-indoor-air-quality-monitor); legacy mapping `confirmed`; last seen 2026-08-18T03:20:34.525000. No native review bridge inferred.
- Conflict: existing candidate product classification disagrees with typed catalog/roster class. Preserve observed labels and propose a reviewed correction separately from source identity.
- Variant/pack: NEEDS_REVIEW. Retailer candidate identifiers, source hashes and all provenance references are retained in the JSON. No known historical effective date is inferred.

### 14. RGSAR-RW

Ring Smart Smoke Alarm, Hardwired with AA Battery Backup

CORE_CONFIRMED. Proposed model key `Kidde|RGSAR-RW`; approved V2 model key unknown. Existing V1 keys: `[{'product_sku_id': 10, 'product_id': 10, 'model_number': 'RGSAR-RW'}]`. Native/archive candidate source Product IDs: `RGSAR-RW`. Exact-code evidence is a nomination, not approval.

- Catalog evidence: [RGSAR-RW](https://www.kidde.com/products/smart/ring-smart-smoke-alarm); observed brand Kidde, category Smoke Alarms, Product Family `RGSAR-RW,RGSAR-RW`. UPC candidates: 047871332762; EAN: unknown; MPN candidates: 21033276, 334373573, S66837. No token-to-pack or historical-period mapping is approved.
- Existing snapshot listing: [Kidde.com / RGSAR-RW](https://www.kidde.com/products/smart/ring-smart-smoke-alarm); legacy mapping `confirmed`; last seen 2026-08-18T03:20:15.380000. No native review bridge inferred.
- Variant/pack: NEEDS_REVIEW. Retailer candidate identifiers, source hashes and all provenance references are retained in the JSON. No known historical effective date is inferred.

### 15. RGSDR-RW

Ring Smart Smoke Alarm, 2 AA Battery Powered

CORE_CONFIRMED. Proposed model key `Kidde|RGSDR-RW`; approved V2 model key unknown. Existing V1 keys: `[{'product_sku_id': 159, 'product_id': 159, 'model_number': 'RGSDR-RW'}]`. Native/archive candidate source Product IDs: `RGSDR-RW`. Exact-code evidence is a nomination, not approval.

- Catalog evidence: [RGSDR-RW](https://www.kidde.com/products/smart/ring-smart-smoke-alarm-aa-battery-powered); observed brand Kidde, category Smoke Alarms, Product Family `RGSDR-RW`. UPC candidates: 047871339112, 047871339785; EAN: unknown; MPN candidates: 21033911, 21033978. No token-to-pack or historical-period mapping is approved.
- Existing snapshot listing: [Kidde.com / RGSDR-RW](https://www.kidde.com/products/smart/ring-smart-smoke-alarm-aa-battery-powered); legacy mapping `confirmed`; last seen 2026-08-18T03:20:17.466000. No native review bridge inferred.
- Variant/pack: NEEDS_REVIEW. Retailer candidate identifiers, source hashes and all provenance references are retained in the JSON. No known historical effective date is inferred.

### 16. RGCUAR-RW

Ring Smart Smoke + CO Alarm, Hardwired with 2 AA Backup Battery

CORE_CONFIRMED. Proposed model key `Kidde|RGCUAR-RW`; approved V2 model key unknown. Existing V1 keys: `[{'product_sku_id': 160, 'product_id': 160, 'model_number': 'RGCUAR-RW'}]`. Native/archive candidate source Product IDs: `RGCUAR-RW`. Exact-code evidence is a nomination, not approval.

- Catalog evidence: [RGCUAR-RW](https://www.kidde.com/products/smart/ring-smart-smoke-co-alarm); observed brand Kidde, category Combination Alarms, Product Family `RGCUAR-RW,RGCUAR-RW`. UPC candidates: 0047871340651, 047871332755; EAN: unknown; MPN candidates: 21033275, S67198, 2013077, 334373575, 21034065. No token-to-pack or historical-period mapping is approved.
- Existing snapshot listing: [Kidde.com / RGCUAR-RW](https://www.kidde.com/products/smart/ring-smart-smoke-co-alarm); legacy mapping `confirmed`; last seen 2026-08-18T03:20:19.547000. No native review bridge inferred.
- Conflict: existing candidate product classification disagrees with typed catalog/roster class. Preserve observed labels and propose a reviewed correction separately from source identity.
- Variant/pack: NEEDS_REVIEW. Retailer candidate identifiers, source hashes and all provenance references are retained in the JSON. No known historical effective date is inferred.

### 17. RGCUDR-RW

Ring Smart Smoke + CO Alarm, 2 AA Battery Powered

CORE_CONFIRMED. Proposed model key `Kidde|RGCUDR-RW`; approved V2 model key unknown. Existing V1 keys: `[{'product_sku_id': 161, 'product_id': 161, 'model_number': 'RGCUDR-RW'}]`. Native/archive candidate source Product IDs: `RGCUDR-RW`. Exact-code evidence is a nomination, not approval.

- Catalog evidence: [RGCUDR-RW](https://www.kidde.com/products/smart/ring-smart-smoke-co-alarm-aa-battery-powered); observed brand Kidde, category Combination Alarms, Product Family `RGCUDR-RW`. UPC candidates: 047871339105, 047871339112, 047871339785; EAN: unknown; MPN candidates: 21033910, 1015221471, 21033911, 21033978, 340313465. No token-to-pack or historical-period mapping is approved.
- Existing snapshot listing: [Kidde.com / RGCUDR-RW](https://www.kidde.com/products/smart/ring-smart-smoke-co-alarm-aa-battery-powered); legacy mapping `confirmed`; last seen 2026-08-18T03:20:21.626000. No native review bridge inferred.
- Conflict: existing candidate product classification disagrees with typed catalog/roster class. Preserve observed labels and propose a reviewed correction separately from source identity.
- Identifier conflict: intended CORE17 **RGCUDR-RW**; **RGUCDR-RW** remains an unapproved alias/source discrepancy. No substitution or equivalence.
- Variant/pack: NEEDS_REVIEW. Retailer candidate identifiers, source hashes and all provenance references are retained in the JSON. No known historical effective date is inferred.

## Three review queues

Queue A contains 16 CORE source-model decisions, ranked by native observations, then class-conflict simplicity and archive observations. They potentially affect 938 native and 120 archive observations; these remain unapproved. Queue B contains 172 non-CORE typed candidate/review decisions (including eight class conflicts and some current-only products), including the class-approved i5000 with its identity join still pending. Queue C contains 133 weak/blocked source decisions including Ring’s 38 candidate native observations. These disjoint queues account for all 321 source Product IDs. The earlier 160 strong-mapping queue is no longer a sequential human task.

| A rank | CORE model | Native / archive potential | Decision boundary |
|---|---|---:|---|
| 1 | 20SD10 | 102 / 0 | Exact typed-code source-to-model association; no SKU/pack inference |
| 2 | 20SA10 | 94 / 0 | Exact typed-code source-to-model association; no SKU/pack inference |
| 3 | 20SAR | 84 / 0 | Exact typed-code source-to-model association; no SKU/pack inference |
| 4 | P4010ACSCO-WF | 68 / 66 | Class discrepancy plus source-to-model association; no SKU/pack inference |
| 5 | 30CUA10 | 67 / 0 | Class discrepancy plus source-to-model association; no SKU/pack inference |
| 6 | 30CUA10-V | 63 / 0 | Exact typed-code source-to-model association; no SKU/pack inference |
| 7 | 30CUAR-V | 59 / 0 | Class discrepancy plus source-to-model association; no SKU/pack inference |
| 8 | 30CUAR | 56 / 0 | Class discrepancy plus source-to-model association; no SKU/pack inference |
| 9 | 20SDR | 54 / 0 | Exact typed-code source-to-model association; no SKU/pack inference |
| 10 | 20SD10-V | 51 / 0 | Exact typed-code source-to-model association; no SKU/pack inference |
| 11 | 30CUDR | 51 / 0 | Class discrepancy plus source-to-model association; no SKU/pack inference |
| 12 | 30CUDR-V | 49 / 0 | Class discrepancy plus source-to-model association; no SKU/pack inference |
| 13 | RGSDR-RW | 42 / 0 | Exact typed-code source-to-model association; no SKU/pack inference |
| 14 | P4010ACSCOAQ-WF | 40 / 54 | Class discrepancy plus source-to-model association; no SKU/pack inference |
| 15 | RGSAR-RW | 30 / 0 | Exact typed-code source-to-model association; no SKU/pack inference |
| 16 | RGCUAR-RW | 28 / 0 | Class discrepancy plus source-to-model association; no SKU/pack inference |

**Smallest next review: one decision, 20SD10 (102 native observations).** Review the catalog Product ID/model/page linkage and the five UPC/MPN alternatives in its evidence record. Decide whether a bounded source-scoped model-level association is supportable, or record the missing origin/variant proof. Do not approve an individual sellable SKU, pack, retailer alias or effective period as part of that decision. No decision here is pre-approved or guaranteed to unlock all 102 observations.

## Power BI recommendation — not applied

Add a standalone CORE17 priority dimension containing CORE flag, number/order, product line, exact model, description and roster class. Connect review facts only through a separately approved source-scoped attribution bridge. Until that exists, expose a clearly labeled candidate-coverage page/table; do not let a CORE selection silently classify or filter unapproved review rows as governed CORE reviews. Use Unknown attribution for unjoined reviews, not Non-CORE. Preserve historical/non-CORE products. Keep roster class distinct from observed source class and approved physical class. Ring uses RGCUDR-RW verbatim; aliases are a separate reviewed table. No report publication or model mutation is part of this recommendation.

## Provenance and execution boundaries

Machine-readable detail: `exports/core17_authoritative_reconciliation_2026-10-03.json`. Governed roster: `data/reference/core17_authoritative_roster_2026-10-03.json`. Decision ledger: `data/manual/core17_scoped_governance_decisions_2026-10-03.json`. Each input is SHA-256-bound. Independent review-level recomputation in `exports/core17_review_evidence_2026-10-03.json` verifies 976 distinct native and 120 distinct archive IDs within their separate scopes; public outputs contain counts only. Retained V1 snapshot was observed 2026-10-03T00:05:46.533416. Live listing status remains unknown. No raw review IDs/text are in this package; no Azure write, Power BI publication or email occurred.
