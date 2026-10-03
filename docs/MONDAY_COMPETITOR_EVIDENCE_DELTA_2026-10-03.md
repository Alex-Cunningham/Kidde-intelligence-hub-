# Competitor official-evidence delta — 2026-10-03

This supplements the existing competitor governance package. It records manufacturer facts for human review; it approves no source-to-catalog join, comparative pairing, or historical generation period. The structured receipt is `exports/monday_competitor_evidence_delta_2026-10-03.json`.

## P4010ACLEDSCO-2: two class conflicts now have decisive physical-model evidence

The [Kidde model-specific product data sheet](https://brand.kidde.com/m/32dd66f0b17f715f/original/PDS_P4010ACLEDSCO-2.pdf) and [user guide](https://brand.kidde.com/m/51cb5a3a3dcf3b66/original/User_Guide_Kidde_P4010ACLEDSCO-2_US_Combo_Strobe.pdf) identify `P4010ACLEDSCO-2` as one integrated **combination smoke and CO alarm with LED strobe**, not a smoke-only physical product. The data sheet specifies photoelectric smoke and electrochemical CO sensors, 120V AC hardwire power, and a sealed 10-year backup for the smoke/CO portion; the strobe requires AC. This resolves the physical product-class question for the two candidate source rows labeled `Smoke Alarm` (`21028057` and `P4010ACLEDSCO-2`). Their raw labels should remain visible as conflicts until a reviewed correction.

The data sheet's ordering table associates **ordering number `21028057`** and **UPC `0-47871-28057-5`** with this model. It gives configuration `Single` and pack quantity `3`, while stating individual units are not sold. Treat `3` as the manufacturer's ordering/carton quantity, **not** a proven consumer three-pack. The source Product ID `21028057` exactly matches the ordering number, and the other source ID exactly matches the model text; neither string match alone proves which Bazaarvoice or retailer reviews belong to that physical variant. Both source joins remain `NEEDS_REVIEW`, with zero mapping approvals.

The sheet is marked **revision 06-2018**. That is a document date, not a launch date, discontinuation date, or valid historical review window. Effective period remains null.

## First Alert sensor detail: model-level evidence only

The [official Resideo catalog entry for SKU `1046791`](https://customer.resideo.com/en-US/Pages/Product.aspx?asc=1&cat=HonECC%2520Catalog&category=Smoke%2520and%2520CO%2520Combination%2520Alarm&catpath=1.2.15.3&pid=1046791&rank=78&v1=ChildProducts.Product.Rank) identifies model `SMCO110V-AC` with **photoelectric and electrochemical** sensors. This fills the model-level sensor detail omitted from the First Alert consumer page for candidate SKU `1046790`. Because the catalog entry is for another SKU, it does not establish `1046790` pack configuration, reviewed listing, or variant equivalence. Those remain open; no pair moves to approved.

## Remaining review gates

- Bind the two P4010 source IDs to actual reviewed physical units and retain their conflicting source labels.
- Confirm First Alert `1046790` sellable pack and reviewed variant; identify exact SKU, UPC, and pack for the `SC2-B10` and `CO710` candidate comparisons.
- Find evidence for model-generation effective periods. None of these official pages or documents supports a dated predecessor-to-successor cutover.
