"""Read-only provider-to-release reconciliation. Never qualifies or imports rows.

Only explicit native identity fields are used. Matching text cannot establish an
identity. Existing IDs with differences remain revisions/holds, not additions.
"""
import hashlib
import json
import re
from collections import defaultdict, Counter
from datetime import date

RETAILERS = {"apish_lowes": "Lowe's", "apish_bestbuy": "Best Buy",
             "scavio_homedepot": "Home Depot US"}


def load_verified(path, digest):
    from pathlib import Path
    raw = Path(path).read_bytes()
    if not re.fullmatch(r"[a-f0-9]{64}", digest) or hashlib.sha256(raw).hexdigest() != digest:
        raise ValueError("EVIDENCE_HASH_MISMATCH")
    return json.loads(raw)


def source_rows(route, payload, listing):
    if route not in RETAILERS:
        raise ValueError("ROUTE_NOT_ENABLED_FOR_RECONCILIATION")
    context = payload.get("data", {}) if route == "scavio_homedepot" else payload
    context_key = {"apish_lowes": "id", "apish_bestbuy": "sku", "scavio_homedepot": "item_id"}[route]
    if str(context.get(context_key)) != listing or not isinstance(context.get("reviews"), list):
        raise ValueError("RESPONSE_LISTING_MISMATCH")
    for row in context["reviews"]:
        raw = row.get("raw", {})
        if route == "apish_lowes":
            identity, provider_identity = row.get("legacy_id"), row.get("id")
            explicit_product = str(raw.get("productId")) == listing
            timestamp = row.get("date")
            namespace = "lowes_legacy"
            if raw.get("legacyId") != identity or raw.get("id") != provider_identity:
                raise ValueError("SOURCE_ID_CROSSWALK_CONFLICT")
        elif route == "apish_bestbuy":
            match = re.match(r"^/site/reviews/submission/(\d+)/review/(\d+)(?:\?|$)", raw.get("writeCommentUrl", ""))
            identity = match[2] if match and match[1] == listing else None
            provider_identity = row.get("id")
            explicit_product = False  # Comment route is not reviewed-product attribution.
            timestamp = row.get("submitted")
            namespace = "bestbuy_comment"
            if raw.get("id") != provider_identity:
                raise ValueError("SOURCE_ID_CROSSWALK_CONFLICT")
        else:
            identity = provider_identity = row.get("id")
            explicit_product = False  # Requested product does not establish own-product attribution.
            timestamp = row.get("submitted_at")
            namespace = "homedepot_reported"
        valid_id = isinstance(identity, str) and bool(re.fullmatch(r"[1-9][0-9]*", identity))
        valid_date = isinstance(timestamp, str) and bool(re.match(r"^\d{4}-\d{2}-\d{2}(?:T|$)", timestamp))
        if valid_date:
            try:
                source_date = date.fromisoformat(timestamp[:10]).isoformat()
            except ValueError:
                valid_date = False
        yield {"native_id": identity if valid_id else None, "provider_id": provider_identity,
               "identity_namespace": namespace, "date": source_date if valid_date else None,
               "date_timestamp": timestamp, "rating": row.get("rating"),
               "text": row.get("text"), "title": row.get("title"),
               "explicit_own_product": explicit_product}


def reconcile(route, payload, baseline, listing, brand):
    index = defaultdict(list)
    for row in baseline:
        if row["Retailer"] == RETAILERS.get(route):
            index[row["ObservationKey"].rsplit(":", 1)[-1]].append(row)
    results, counts, seen = [], Counter(), set()
    for source in source_rows(route, payload, listing):
        identity = source["native_id"]
        result = {k: source[k] for k in ("native_id", "provider_id", "identity_namespace", "date", "explicit_own_product")}
        if identity is None or source["date"] is None or type(source["rating"]) is not int or source["rating"] not in range(1, 6):
            disposition = "INVALID_REQUIRED_FIELD"
        elif identity in seen:
            disposition = "DUPLICATE_SOURCE_ID_REQUIRES_REVIEW"
        elif len(index[identity]) > 1:
            disposition = "AMBIGUOUS_ACCEPTED_NAMESPACE"
            result["accepted_keys"] = [r["ObservationKey"] for r in index[identity]]
        elif not index[identity]:
            disposition = "UNSEEN_ID_PENDING_SOURCE_QUALIFICATION"
        else:
            accepted = index[identity][0]
            expected = {"Brand": brand, "SourceListing": listing, "SourceDate": source["date"],
                        "Rating": source["rating"], "ReviewText": source["text"], "ReviewTitle": source["title"]}
            differences = [k for k, value in expected.items() if accepted.get(k) != value]
            result.update(accepted_key=accepted["ObservationKey"], difference_fields=differences)
            disposition = "EXISTING_ID_DIFFERENCE_HELD" if differences else "EXACT_ACCEPTED_MATCH"
        seen.add(identity)
        result["disposition"] = disposition
        counts[disposition] += 1
        results.append(result)
    return {"route": route, "listing": listing, "brand": brand, "rows": len(results),
            "counts": dict(counts), "records": results, "accepted_additions": 0,
            "source_qualified": False, "writes_performed": False,
            "note": "Identity reconciliation only. No fuzzy crosswalk, source qualification or completeness claim."}
