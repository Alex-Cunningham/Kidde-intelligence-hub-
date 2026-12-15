"""Private scheduled provider captures. Never writes accepted data or Power BI."""
from __future__ import annotations
import argparse
import hashlib
import json
import os
import re
from pathlib import Path
from urllib.parse import urlsplit
from control import ControlError, Escrow, GitHubState
from src.acquisition import apish_client, apish_bestbuy_client, scavio_homedepot_client

ROOT = Path(__file__).resolve().parent
ROUTES = {
    "apish_lowes": ("apish", "KIDDE_APISH_EVALUATION_KEY", "www.lowes.com", "Lowe's", 1,
                    apish_client.ApishEvaluation, apish_client._request),
    "apish_bestbuy": ("apish", "KIDDE_APISH_EVALUATION_KEY", "www.bestbuy.com", "Best Buy", 1,
                      apish_bestbuy_client.ApishBestBuyEvaluation, apish_bestbuy_client._request),
    "scavio_homedepot": ("scavio", "KIDDE_SCAVIO_EVALUATION_KEY", "www.homedepot.com", "Home Depot US", 2,
                         scavio_homedepot_client.ScavioHomeDepotEvaluation, scavio_homedepot_client._request),
}

# Only fixed codes may cross into artifacts/logs. Exception strings may contain keys.
CONTROL_CODES = frozenset({
    "REMOTE_STATE_UNAVAILABLE_NO_DISPATCH", "REMOTE_STATE_RESPONSE_INVALID",
    "REMOTE_STATE_MUST_EXIST", "ESCROW_ALLOCATION_CHANGED", "ESCROW_SCHEMA_INVALID",
    "PREPAID_ALLOCATION_EXPIRED", "UNALLOCATED_PROVIDER_OR_COST",
    "CANONICAL_RESERVATION_REQUIRED", "CANONICAL_ALLOCATION_UNITS_MISMATCH",
    "OVERAGE_PROHIBITED", "DISPATCH_ALREADY_RESERVED_NO_REPLAY",
    "PERSISTED_SOURCE_HOLD", "PRIOR_PROVIDER_OUTCOME_UNKNOWN", "PREPAID_ESCROW_EXHAUSTED",
    "PAID_COLLECTION_PAUSED_BY_USER", "EXECUTION_POLICY_UNVERIFIED",
})


def paid_collection_paused():
    try:
        policy = json.loads((ROOT / "config/execution-policy.json").read_text())
    except (OSError, ValueError):
        raise ControlError("EXECUTION_POLICY_UNVERIFIED") from None
    if not isinstance(policy, dict) or policy.get("schema_version") != 1 or type(policy.get("paid_collection_paused")) is not bool:
        raise ControlError("EXECUTION_POLICY_UNVERIFIED")
    return policy["paid_collection_paused"]


def require_paid_authorization():
    if paid_collection_paused():
        raise ControlError("PAID_COLLECTION_PAUSED_BY_USER")


def control_failure(route, error, escrow=None):
    code = error.args[0] if error.args else None
    code = code if isinstance(code, str) and code in CONTROL_CODES else "UNCLASSIFIED_CONTROL_FAILURE"
    result = {"route": route, "disposition": "BLOCKED_" + code,
              "reason": code, "accepted_observations": 0}
    if escrow is not None and route in ROUTES:
        provider = ROUTES[route][0]
        result["controls"] = {
            "expires_at": escrow.config["expires_at"],
            "account_hold_present": bool(escrow.state["account_holds"].get(provider)),
            "route_hold_present": bool(escrow.state["route_holds"].get(route)),
        }
    return result


def validate_targets(targets):
    seen = set()
    for target in targets:
        route = target["route"]
        if route == "scavio_walmart":  # Retained explicit attribution hold; no live adapter enabled.
            if not target.get("prior_hold"):
                raise ValueError("WALMART_QUALIFICATION_HOLD_REQUIRED")
            continue
        if route not in ROUTES or route in seen or target.get("page") != 1:
            raise ValueError("INVALID_OR_DUPLICATE_PILOT_ROUTE")
        seen.add(route)
        binding = target["binding"]
        u = urlsplit(binding["source_url"])
        if (not re.fullmatch(r"[1-9][0-9]{3,19}", binding["listing_id"])
                or u.scheme != "https" or u.hostname != ROUTES[route][2]
                or u.username or u.password or binding["retailer"] != ROUTES[route][3]
                or not binding.get("evidence") or not binding.get("brand")
                or not re.fullmatch(r"[a-f0-9]{64}", target.get("inventory_sha256", ""))):
            raise ValueError("EXACT_INVENTORY_BINDING_REQUIRED")


def capture(target, escrow, output, run_id, transport=None):
    require_paid_authorization()
    route = target["route"]
    provider, credential, _, _, units, client, default_transport = ROUTES[route]
    # Stop before the client marks a local session as inflight or reads credentials.
    # reserve() repeats this check immediately before any HTTP dispatch.
    escrow.check_available(provider, route, units)
    listing = target["binding"]["listing_id"]
    request_id = f"{run_id}:{route}:{listing}:1"
    response = {}

    def bounded_transport(parameters, timeout, max_bytes):
        escrow.reserve(request_id, provider, route, units)
        status, headers, raw = (transport or default_transport)(parameters, timeout, max_bytes)
        # Retain no secret-bearing transport object outside this call.
        response.update(status=status, sha256=hashlib.sha256(raw).hexdigest())
        try:
            value = json.loads(raw)
            response["actual_units"] = value.get("credits_used") if isinstance(value, dict) else None
        except (ValueError, UnicodeError):
            response["actual_units"] = None
        return status, headers, raw

    evaluation = client(credential_env=credential, output_dir=output,
                        evaluation_authorized=True, request_budget=1,
                        timeout=60, transport=bounded_transport)
    if route == "apish_lowes":
        report = evaluation.page(product_id=listing, page=1, sort_by="newest")
    elif route == "apish_bestbuy":
        report = evaluation.page(sku=listing, page=1, sort_by="newest")
    else:
        report = evaluation.page(listing, page=1)
    escrow.finish(request_id, response_sha256=response["sha256"],
                  actual_units=response.get("actual_units"), status=response["status"],
                  schema_ok=report.get("schema_usable_for_evaluation") is True)
    return {"route": route, "listing_id": listing, "brand": target["binding"]["brand"],
            "schema_valid": report.get("schema_usable_for_evaluation") is True,
            "errors": report.get("errors", []), "counts": report.get("counts", {}),
            "evidence": report.get("evidence"), "http_status": report.get("http_status"),
            "reported_credits": response.get("actual_units"),
            "disposition": "OBSERVED_ONLY_PENDING_QUALIFICATION",
            "accepted_observations": 0}


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--collect", action="store_true")
    parser.add_argument("--check-controls", action="store_true",
                        help="Read remote budget/holds only; never spend or collect")
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--source", choices=("all", *ROUTES), default="all")
    args = parser.parse_args(argv)
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,100}", args.run_id):
        raise ValueError("INVALID_RUN_ID")
    targets = json.loads((ROOT / "config/targets.json").read_text())
    validate_targets(targets)
    config = json.loads((ROOT / "config/allocation.json").read_text())
    out = ROOT / "artifacts" / args.run_id
    out.mkdir(parents=True, exist_ok=False)
    checking = args.check_controls and not args.collect
    result = {"run_id": args.run_id, "mode": "collect" if args.collect else "control_check" if checking else "validation_only",
              "scope": "One page per verified route; not full weekly delta or complete coverage",
              "accepted_observations": 0, "production_sql_modified": False,
              "power_bi_modified": False, "automatic_retries": 0, "sources": []}
    try:
        try:
            paused = paid_collection_paused()
            result["paid_collection_paused_by_user"] = paused
            escrow = Escrow(GitHubState(), config) if args.collect or checking else None
        except ControlError as error:
            result["sources"].append(control_failure("control_plane", error))
            return 3
        except Exception:
            result["sources"].append({"route": "control_plane", "disposition": "BLOCKED_REMOTE_ESCROW_UNAVAILABLE"})
            return 3
        for target in targets:
            route = target["route"]
            if args.source != "all" and args.source != route:
                continue
            if target.get("prior_hold"):
                row = {"route": route, "disposition": "BLOCKED_EXISTING_SOURCE_HOLD",
                       "reason": target["prior_hold"], "accepted_observations": 0}
            elif checking:
                try:
                    provider, _, _, _, units, _, _ = ROUTES[route]
                    controls = escrow.check_available(provider, route, units)
                    row = {"route": route, "disposition": "BLOCKED_PAID_COLLECTION_PAUSED_BY_USER" if paused else "CONTROL_CHECK_READY",
                           "controls": controls, "accepted_observations": 0}
                except ControlError as error:
                    row = control_failure(route, error, escrow)
            elif not args.collect:
                row = {"route": route, "disposition": "CONFIG_VALIDATED_NO_REQUEST"}
            else:
                try:
                    row = capture(target, escrow, out / route, args.run_id)
                except ControlError as error:
                    row = control_failure(route, error, escrow)
                except Exception:
                    # Never include arbitrary exception text: may contain credentials.
                    row = {"route": route, "disposition": "BLOCKED_CHECK_PRIVATE_CONTROL_STATE",
                           "accepted_observations": 0}
            result["sources"].append(row)
    finally:
        control_blocked = any(x["disposition"].startswith("BLOCKED_") for x in result["sources"])
        result["status"] = (("CONTROLS_BLOCKED" if control_blocked else "CONTROLS_READY") if checking else
                            "VALIDATION_BLOCKED" if control_blocked and not args.collect else
                            "VALIDATED_NO_REQUEST" if not args.collect else
                            "CAPTURED_PENDING_QUALIFICATION" if all(
                                x.get("schema_valid") is True for x in result["sources"]) else "PARTIAL_OR_BLOCKED")
        (out / "provider_run_report.json").write_text(json.dumps(result, indent=2) + "\n")
        if os.getenv("GITHUB_STEP_SUMMARY"):
            with open(os.environ["GITHUB_STEP_SUMMARY"], "a") as h:
                h.write("## Provider capture: " + result["status"] + "\n\n")
                h.write("Raw observations remain separate from accepted data. No SQL or Power BI changes.\n\n")
                for row in result["sources"]:
                    h.write(f"- {row['route']}: {row.get('disposition')}; schema valid: {row.get('schema_valid', 'not tested')}\n")
                    if row.get("controls"):
                        h.write("  - Controls: " + json.dumps(row["controls"], sort_keys=True) + "\n")
                h.write("\nBlocked controls must be reconciled; rerunning does not renew prepaid authorization or clear holds.\n")
        print(json.dumps({"status": result["status"], "report": str(out / "provider_run_report.json"),
                          "accepted_observations": 0}))
    return 0 if result["status"] in ("VALIDATED_NO_REQUEST", "CONTROLS_READY") else 2 if result["status"] == "CAPTURED_PENDING_QUALIFICATION" else 3


if __name__ == "__main__":
    raise SystemExit(main())
