"""Refresh an approved shared-workspace model once, then reconcile live data.

This adapter does not upload data, change the model, obtain permissions, or
activate a release. The approved source must already be staged. Persist the
journal outside an ephemeral runner before enabling dispatch. An uncertain POST
is deliberately held rather than retried: Power BI offers no idempotency key.
"""
import json
import re
import sqlite3
import urllib.error
import urllib.request
from urllib.parse import urlparse

from pipeline import canonical, metrics, sha, validate_row

ROOT = "https://api.powerbi.com/v1.0/myorg"
INTEGER_METRICS = ("total_ratings", "total_reviews", "rating_sum", "top_two_count",
                   "bottom_two_count", "dated_2026")
GUID = re.compile(r"[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}\Z")


class PublicationError(RuntimeError):
    pass


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise PublicationError("UNEXPECTED_REDIRECT")


class PowerBIHTTP:
    """A caller supplies a short-lived Power BI audience token; never log it."""
    def __init__(self, token):
        self.token = token
        self.opener = urllib.request.build_opener(NoRedirect())

    def request(self, method, url, body=None):
        parsed = urlparse(url)
        if (parsed.scheme != "https" or parsed.netloc != "api.powerbi.com" or
                not parsed.path.startswith("/v1.0/myorg/groups/")):
            raise PublicationError("UNAPPROVED_MICROSOFT_URL")
        token = self.token()
        if not isinstance(token, str) or not token or any(c.isspace() for c in token):
            raise PublicationError("INVALID_ACCESS_TOKEN")
        req = urllib.request.Request(url, method=method,
            data=None if body is None else canonical(body).encode(),
            headers={"Authorization": "Bearer " + token,
                     "Content-Type": "application/json", "Accept": "application/json"})
        try:
            with self.opener.open(req, timeout=30) as response:
                raw = response.read(4_000_001)
                if len(raw) > 4_000_000:
                    raise PublicationError("RESPONSE_TOO_LARGE")
                return response.status, dict(response.headers), json.loads(raw) if raw else {}
        except urllib.error.HTTPError as error:
            # Never include response bodies, authorization headers or request text.
            raise PublicationError("POWER_BI_HTTP_" + str(error.code)) from None
        except (urllib.error.URLError, TimeoutError):
            raise PublicationError("POWER_BI_TRANSPORT_UNCERTAIN") from None


class RefreshJournal:
    def __init__(self, path):
        self.db = sqlite3.connect(path)
        self.db.execute("""CREATE TABLE IF NOT EXISTS refresh_attempts(
            release TEXT PRIMARY KEY, model TEXT NOT NULL, digest TEXT NOT NULL,
            state TEXT NOT NULL, request_id TEXT, baseline TEXT NOT NULL)""")
        self.db.commit()


class PowerBIRefresh:
    def __init__(self, http, journal, workspace_id, model_id, table_name="Recovery Observations"):
        if not GUID.fullmatch(workspace_id) or not GUID.fullmatch(model_id):
            raise ValueError("APPROVED_WORKSPACE_AND_MODEL_IDS_REQUIRED")
        self.http, self.journal = http, journal
        if table_name not in ("Recovery Observations", "Observations"):
            raise ValueError("APPROVED_SOURCE_TABLE_REQUIRED")
        self.table_name = table_name
        self.model = workspace_id + "/" + model_id
        self.base = ROOT + "/groups/" + workspace_id + "/datasets/" + model_id

    def _history(self):
        status, _, data = self.http.request("GET", self.base + "/refreshes?$top=60")
        history = data.get("value")
        if status != 200 or not isinstance(history, list) or any(
                not isinstance(r, dict) or not isinstance(r.get("requestId"), str)
                or not isinstance(r.get("status"), str) for r in history):
            raise PublicationError("INVALID_REFRESH_HISTORY")
        return history

    @staticmethod
    def _validate(envelope):
        rows = envelope.get("rows")
        if envelope.get("schema_version") != 1 or not isinstance(rows, list) or not rows:
            raise ValueError("INVALID_RELEASE_ENVELOPE")
        for row in rows:
            validate_row(row)
        if (len({r["ObservationKey"] for r in rows}) != len(rows) or
            envelope.get("expected_rows") != len(rows) or
            envelope.get("sha256") != sha(canonical(rows).encode()) or
            envelope.get("metrics") != metrics(rows) or
            not re.fullmatch(r"[A-Za-z0-9_-]{1,100}", envelope.get("release", ""))):
            raise ValueError("RELEASE_ENVELOPE_MISMATCH")

    def dispatch(self, envelope):
        self._validate(envelope)
        db = self.journal.db
        # Claim before network mutation; concurrent workers cannot both dispatch.
        try:
            db.execute("BEGIN IMMEDIATE")
            old = db.execute("SELECT model,digest,state,request_id FROM refresh_attempts WHERE release=?",
                             (envelope["release"],)).fetchone()
            if old:
                if old[:2] != (self.model, envelope["sha256"]):
                    raise PublicationError("REFRESH_RELEASE_CONFLICT")
                db.rollback()
                return {"state": old[2], "request_id": old[3], "replayed": True}
            history = self._history()
            if any(r["status"] not in ("Completed", "Failed", "Cancelled", "Disabled") for r in history):
                raise PublicationError("ANOTHER_REFRESH_IS_ACTIVE")
            db.execute("INSERT INTO refresh_attempts VALUES(?,?,?,'dispatching',NULL,?)",
                       (envelope["release"], self.model, envelope["sha256"], canonical(history)))
            db.commit()
        except Exception:
            db.rollback()
            raise
        # A crash after this commit must never cause an automatic second POST.
        status, headers, _ = self.http.request("POST", self.base + "/refreshes", {})
        lowered = {k.lower(): v for k, v in headers.items()}
        request_id = lowered.get("x-ms-request-id")
        if status != 202 or not request_id or not GUID.fullmatch(request_id):
            raise PublicationError("REFRESH_RECEIPT_UNCERTAIN")
        with db:
            db.execute("UPDATE refresh_attempts SET state='submitted',request_id=? WHERE release=?",
                       (request_id, envelope["release"]))
        return {"state": "submitted", "request_id": request_id, "replayed": False}

    def verify(self, envelope):
        self._validate(envelope)
        db = self.journal.db
        row = db.execute("SELECT model,digest,state,request_id FROM refresh_attempts WHERE release=?",
                         (envelope["release"],)).fetchone()
        if not row:
            return False
        if row[:2] != (self.model, envelope["sha256"]):
            raise PublicationError("REFRESH_RELEASE_CONFLICT")
        if not row[3]:
            raise PublicationError("UNCERTAIN_REFRESH_REQUIRES_RECEIPT_RECONCILIATION")
        found = [h for h in self._history() if h["requestId"] == row[3]]
        if len(found) != 1:
            raise PublicationError("REFRESH_RECEIPT_NOT_IN_HISTORY")
        state = found[0]["status"]
        if state in ("Failed", "Cancelled", "Disabled"):
            raise PublicationError("REFRESH_" + state.upper())
        if state != "Completed":
            return False
        # Release metadata must come from the same approved source as Observations.
        query = '''EVALUATE ROW(
"release", SELECTEDVALUE('ReleaseMetadata'[release]),
"sha256", SELECTEDVALUE('ReleaseMetadata'[sha256]),
"total_ratings", COUNTROWS('Observations'),
"total_reviews", COUNTROWS(FILTER('Observations', LEN(TRIM(COALESCE('Observations'[ReviewText], ""))) > 0)),
"rating_sum", SUM('Observations'[Rating]),
"top_two_count", COUNTROWS(FILTER('Observations', 'Observations'[Rating] >= 4)),
"bottom_two_count", COUNTROWS(FILTER('Observations', 'Observations'[Rating] <= 2)),
"dated_2026", COUNTROWS(FILTER('Observations', YEAR('Observations'[SourceDate]) = 2026)))'''
        query = query.replace("'Observations'", "'" + self.table_name + "'")
        status, _, result = self.http.request("POST", self.base + "/executeQueries",
            {"queries": [{"query": query}], "serializerSettings": {"includeNulls": True}})
        try:
            results = result["results"]
            if status != 200 or "error" in result or len(results) != 1 or "error" in results[0]:
                raise ValueError()
            tables = results[0]["tables"]
            if len(tables) != 1 or "error" in tables[0] or len(tables[0]["rows"]) != 1:
                raise ValueError()
            live = tables[0]["rows"][0]
            expected = {"[release]": envelope["release"], "[sha256]": envelope["sha256"]}
            expected.update({"[" + k + "]": envelope["metrics"][k] for k in INTEGER_METRICS})
            if any(type(live.get("[" + k + "]")) is not int for k in INTEGER_METRICS):
                raise ValueError()
            if live != expected:
                raise ValueError()
        except (KeyError, TypeError, ValueError, IndexError):
            raise PublicationError("LIVE_MODEL_POSTFLIGHT_MISMATCH") from None
        with db:
            db.execute("UPDATE refresh_attempts SET state='verified' WHERE release=?", (envelope["release"],))
        return True
