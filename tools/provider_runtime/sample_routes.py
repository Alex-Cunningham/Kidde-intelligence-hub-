"""Bounded evidence probes for documented public-sample routes.

These routes cannot establish a full weekly delta. No aggregate, snippet,
foreign-marketplace fallback or unqualified provider ID becomes a review row.
"""
import argparse
import hashlib
import http.client
import json
import re
from pathlib import Path
from control import Escrow, GitHubState
from run import require_paid_authorization
from src.acquisition.credentials import load_credential

ROOT = Path(__file__).resolve().parent
ROUTES = {
    "apish_amazon": {"provider": "apish", "credential": "KIDDE_APISH_EVALUATION_KEY",
        "host": "api.api.sh", "path": "/amazon/v1/reviews", "units": 5,
        "docs": "https://api.sh/docs/amazon-reviews", "full_delta_available": False},
    "scavio_target": {"provider": "scavio", "credential": "KIDDE_SCAVIO_EVALUATION_KEY",
        "host": "api.scavio.dev", "path": "/api/v1/target/reviews", "units": 1,
        "docs": "https://scavio.dev/docs/target-reviews", "full_delta_available": False},
}


def audit(payload, route, listing):
    """Describe usable source fields without promoting observations."""
    if not isinstance(payload, dict):raise ValueError("SOURCE_SCHEMA_DRIFT")
    d = payload if route == "apish_amazon" else payload.get("data")
    if not isinstance(d, dict):raise ValueError("SOURCE_SCHEMA_DRIFT")
    identity_field = "asin" if route == "apish_amazon" else "tcin"
    if d.get(identity_field) != listing:raise ValueError("LISTING_IDENTITY_CONFLICT")
    rows = d.get("reviews")
    if not isinstance(rows, list) or any(not isinstance(r, dict) for r in rows):
        raise ValueError("REVIEWS_ARRAY_SCHEMA_DRIFT")
    review_id_field = "id" if route == "apish_amazon" else "review_id"
    return {"raw_rows": len(rows), "row_field_names": sorted({k for r in rows for k in r}),
        "identity_field": review_id_field,
        "rows_with_id": sum(isinstance(r.get(review_id_field), str) and bool(r[review_id_field]) for r in rows),
        "aggregate_not_ingested": True, "accepted_observations": 0,
        "full_delta_available": False, "disposition": "SAMPLE_ONLY_PENDING_QUALIFICATION",
        "marketplace": d.get("reviews_from"), "sign_in_required": d.get("sign_in_required"),
        "no_pagination": True}


def capture(route, listing, run_id, output, escrow):
    # The user's Amazon pause applies even to a manually invoked sample probe.
    # Check it before credentials, output files, reservations or HTTP dispatch.
    if route == 'apish_amazon':
        raise ValueError('AMAZON_PAUSED_BY_USER_NO_DISPATCH')
    require_paid_authorization()
    cfg = ROUTES[route]
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,100}", run_id):raise ValueError("INVALID_RUN_ID")
    if not re.fullmatch(r"B[A-Z0-9]{9}" if route == "apish_amazon" else r"[1-9][0-9]{6,12}", listing):
        raise ValueError("INVALID_LISTING_ID")
    secret = load_credential(cfg["credential"])
    if not secret:raise ValueError("CREDENTIAL_UNAVAILABLE")
    out = Path(output);out.mkdir(parents=True, exist_ok=False)
    request_id = f"{run_id}:{route}:{listing}:1"
    escrow.reserve(request_id, cfg["provider"], route, cfg["units"])
    conn = http.client.HTTPSConnection(cfg["host"], timeout=60)
    try:
        if route == "apish_amazon":
            conn.request("GET", cfg["path"] + "?url=" + listing + "&sort=recent",
                         headers={"x-api-key": secret, "Accept": "application/json"})
        else:
            conn.request("POST", cfg["path"], body=json.dumps({"tcin": listing}),
                         headers={"Authorization": "Bearer " + secret, "Content-Type": "application/json"})
        response = conn.getresponse();raw = response.read(10 * 1024 * 1024 + 1)
        if len(raw) > 10 * 1024 * 1024 or secret.encode() in raw:
            raise ValueError("OVERSIZED_OR_SECRET_ECHO_RESPONSE")
        path = out / "response.json";path.write_bytes(raw);path.chmod(0o600)
        digest = hashlib.sha256(raw).hexdigest()
        try:
            payload = json.loads(raw)
            result = audit(payload, route, listing) if response.status == 200 else {}
        except (ValueError, UnicodeError):
            payload = {};result = {}
        units = payload.get("credits_used") if isinstance(payload, dict) else None
        escrow.finish(request_id, response_sha256=digest, actual_units=units,
                      status=response.status, schema_ok=bool(result))
        report = {"route": route, "listing": listing, "http_status": response.status,
                  "source_sha256": digest, "reported_credits": units,
                  "docs": cfg["docs"], "automatic_retries": 0,
                  "accepted_observations": 0, **result}
        (out / "report.json").write_text(json.dumps(report, indent=2) + "\n")
        return report
    finally:
        conn.close()


def main():
    p = argparse.ArgumentParser();p.add_argument("--route", required=True, choices=ROUTES)
    p.add_argument("--listing", required=True);p.add_argument("--run-id", required=True)
    p.add_argument("--output", required=True);args = p.parse_args()
    config = json.loads((ROOT / "config/allocation.json").read_text())
    report = capture(args.route, args.listing, args.run_id, args.output, Escrow(GitHubState(), config))
    print(json.dumps(report))


if __name__ == "__main__":main()
