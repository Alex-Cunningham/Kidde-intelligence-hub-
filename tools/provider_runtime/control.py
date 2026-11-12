"""Bounded cloud credit escrow. CAS commits dispatch intent before provider HTTP.

The canonical Mac ledger reserves the entire allowance first. This state only
suballocates that reservation; it is never a fresh source of provider credits.
Reservations consume their upper bound forever, including failed/unknown calls.
"""
from __future__ import annotations
import base64
import copy
import hashlib
import json
import subprocess
from datetime import datetime, timezone

REPOSITORY = "Alex-Cunningham/Kidde-intelligence-hub-"
BRANCH = "weekly-provider-state"
STATE_PATH = "provider-credit-state.json"


class ControlError(ValueError):
    pass


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


class GitHubState:
    """Existing private repository only; API failures never imply permission."""
    def __init__(self):
        self.sha = None

    def _api(self, method, path, body=None):
        command = ["gh", "api", "--method", method, path]
        if body is not None:
            command += ["--input", "-"]
        result = subprocess.run(command, input=json.dumps(body) if body is not None else None,
                                capture_output=True, text=True, timeout=45)
        if result.returncode:
            raise ControlError("REMOTE_STATE_UNAVAILABLE_NO_DISPATCH")
        try:
            return json.loads(result.stdout)
        except ValueError:
            raise ControlError("REMOTE_STATE_RESPONSE_INVALID") from None

    def read(self):
        value = self._api("GET", f"repos/{REPOSITORY}/contents/{STATE_PATH}?ref={BRANCH}")
        self.sha = value["sha"]
        return json.loads(base64.b64decode(value["content"]))

    def commit(self, value):
        if not self.sha:
            raise ControlError("REMOTE_STATE_MUST_EXIST")
        response = self._api("PUT", f"repos/{REPOSITORY}/contents/{STATE_PATH}", {
            "message": "Record bounded provider dispatch state",
            "branch": BRANCH, "sha": self.sha,
            "content": base64.b64encode((json.dumps(value, indent=2) + "\n").encode()).decode()})
        self.sha = response["content"]["sha"]


class Escrow:
    def __init__(self, store, config, now=None):
        self.store = store
        self.config = config
        self.now = now or (lambda: datetime.now(timezone.utc))
        self.state = store.read()
        if self.state.get("allocation_sha256") != digest(config):
            raise ControlError("ESCROW_ALLOCATION_CHANGED")
        if self.state.get("schema_version") != 1:
            raise ControlError("ESCROW_SCHEMA_INVALID")

    def reserve(self, request_id, provider, route, units):
        now = self.now()
        if now >= datetime.fromisoformat(self.config["expires_at"]):
            raise ControlError("PREPAID_ALLOCATION_EXPIRED")
        if provider not in self.config["accounts"] or type(units) is not int or units < 1:
            raise ControlError("UNALLOCATED_PROVIDER_OR_COST")
        account = self.config["accounts"][provider]
        if account.get("canonical_reservation", {}).get("dispatch_permitted") is not True:
            raise ControlError("CANONICAL_RESERVATION_REQUIRED")
        if account.get("units") != account["canonical_reservation"].get("units"):
            raise ControlError("CANONICAL_ALLOCATION_UNITS_MISMATCH")
        if account["canonical_reservation"].get("max_extra_cents") != 0:
            raise ControlError("OVERAGE_PROHIBITED")
        attempts = self.state["attempts"]
        if request_id in attempts:
            raise ControlError("DISPATCH_ALREADY_RESERVED_NO_REPLAY")
        if self.state["account_holds"].get(provider) or self.state["route_holds"].get(route):
            raise ControlError("PERSISTED_SOURCE_HOLD")
        if any(x["provider"] == provider and x["state"] == "dispatching" for x in attempts.values()):
            raise ControlError("PRIOR_PROVIDER_OUTCOME_UNKNOWN")
        used = sum(x["reserved_units"] for x in attempts.values() if x["provider"] == provider)
        if used + units > account["units"]:
            raise ControlError("PREPAID_ESCROW_EXHAUSTED")
        new = copy.deepcopy(self.state)
        new["attempts"][request_id] = {"provider": provider, "route": route,
            "reserved_units": units, "state": "dispatching", "at": now.isoformat()}
        self.store.commit(new)  # CAS failure or uncertain commit stops BEFORE HTTP.
        self.state = new

    def finish(self, request_id, *, response_sha256, actual_units, status, schema_ok):
        new = copy.deepcopy(self.state)
        row = new["attempts"][request_id]
        row.update(state="captured", response_sha256=response_sha256,
                   actual_units=actual_units, http_status=status, schema_ok=schema_ok)
        if type(actual_units) is not int or actual_units < 0 or actual_units > row["reserved_units"]:
            new["account_holds"][row["provider"]] = "UNVERIFIED_OR_EXCESS_PROVIDER_CHARGE"
        if status in (401, 402, 403, 429) or 300 <= status < 400 or status >= 500:
            new["account_holds"][row["provider"]] = "PROVIDER_ACCESS_OR_TRANSPORT_FAILURE"
        elif status != 200 or not schema_ok:
            new["route_holds"][row["route"]] = "SOURCE_CONTRACT_UNVERIFIED"
        self.store.commit(new)
        self.state = new

