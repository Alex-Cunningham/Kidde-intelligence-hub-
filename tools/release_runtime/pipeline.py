"""Immutable internal review releases and recoverable publication outbox.

No production SQL, browser session, provider credential or assumed source
qualification. The existing importer remains the first source-format gate.
This module consumes its qualified, identity-bearing output only.
"""
from __future__ import annotations
import hashlib
import json
import re
import sqlite3
from collections import Counter
from datetime import date
from pathlib import Path

RETAILERS = {"Amazon", "Target", "Walmart", "Best Buy", "Kidde.com", "Lowe's",
             "Home Depot US", "Home Depot Canada"}
REQUIRED = {"ObservationKey", "Brand", "Retailer", "SourceListing", "ProductLabel",
            "SourceDate", "DateBasis", "Rating", "EvidenceSHA256"}


def canonical(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def sha(value):
    return hashlib.sha256(value).hexdigest()


def read_verified(path, expected):
    raw = Path(path).read_bytes()
    if not re.fullmatch(r"[a-f0-9]{64}", expected) or sha(raw) != expected:
        raise ValueError("EVIDENCE_HASH_MISMATCH")
    return json.loads(raw)


def validate_row(row):
    if not isinstance(row, dict) or not REQUIRED <= row.keys():
        raise ValueError("REQUIRED_FIELD_LOSS")
    for key in REQUIRED - {"Rating"}:
        if not isinstance(row[key], str) or not row[key].strip():
            raise ValueError("REQUIRED_FIELD_LOSS:" + key)
    if type(row["Rating"]) is not int or row["Rating"] not in range(1, 6):
        raise ValueError("INVALID_RATING")
    if row.get("ReviewText") is not None and not isinstance(row["ReviewText"], str):
        raise ValueError("INVALID_OPTIONAL_TEXT")
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", row["SourceDate"]):
        raise ValueError("INVALID_DATE")
    if date.fromisoformat(row["SourceDate"]) > date.today():
        raise ValueError("FUTURE_DATE")
    if not re.fullmatch(r"[a-f0-9]{64}", row["EvidenceSHA256"]):
        raise ValueError("INVALID_EVIDENCE_HASH")


def metrics(rows):
    counts = Counter()
    for r in rows:
        counts["total_ratings"] += 1
        counts["total_reviews"] += bool(r.get("ReviewText") and r["ReviewText"].strip())
        counts["rating_sum"] += r["Rating"]
        counts["top_two_count"] += r["Rating"] >= 4
        counts["bottom_two_count"] += r["Rating"] <= 2
        counts["dated_2026"] += r["SourceDate"].startswith("2026-")
    result = {k: counts[k] for k in ("total_ratings", "total_reviews", "rating_sum",
                                   "top_two_count", "bottom_two_count", "dated_2026")}
    n = counts["total_ratings"]
    result.update(rating_score=counts["rating_sum"] / n if n else None,
                  top_two_box=counts["top_two_count"] / n if n else None,
                  bottom_two_box=counts["bottom_two_count"] / n if n else None)
    return result


class Releases:
    def __init__(self, path):
        self.db = sqlite3.connect(path)
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS releases(
          id TEXT PRIMARY KEY, parent TEXT, sha TEXT NOT NULL,
          rows_json TEXT NOT NULL, metrics_json TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS active(singleton INTEGER PRIMARY KEY CHECK(singleton=1),
          release_id TEXT NOT NULL REFERENCES releases(id));
        CREATE TABLE IF NOT EXISTS holds(identity TEXT PRIMARY KEY, reason TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS receipts(batch TEXT PRIMARY KEY, sha TEXT NOT NULL,
          release_id TEXT NOT NULL REFERENCES releases(id), result TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS outbox(release_id TEXT NOT NULL REFERENCES releases(id),
          destination TEXT NOT NULL, state TEXT NOT NULL, receipt TEXT,
          PRIMARY KEY(release_id,destination));
        """)

    def active(self):
        r = self.db.execute("SELECT release_id FROM active WHERE singleton=1").fetchone()
        return r[0] if r else None

    def rows(self, release=None):
        row = self.db.execute("SELECT rows_json FROM releases WHERE id=?",
                              (release or self.active(),)).fetchone()
        if not row:
            raise ValueError("RELEASE_NOT_FOUND")
        return json.loads(row[0])

    def seed(self, path, digest, release_id, protected_holds):
        rows = read_verified(path, digest)
        if not isinstance(rows, list) or not rows:
            raise ValueError("NONEMPTY_BASELINE_REQUIRED")
        ids = set()
        for row in rows:
            validate_row(row)
            if row["ObservationKey"] in ids:
                raise ValueError("BASELINE_DUPLICATE_IDENTITY")
            ids.add(row["ObservationKey"])
        encoded = canonical(rows)
        with self.db:
            prior = self.db.execute("SELECT sha FROM releases WHERE id=?", (release_id,)).fetchone()
            if prior:
                if prior[0] != sha(encoded.encode()):
                    raise ValueError("BASELINE_REVISION_CONFLICT")
            elif self.active():
                raise ValueError("EXISTING_BASELINE_CANNOT_BE_REPLACED")
            else:
                self.db.execute("INSERT INTO releases VALUES(?,NULL,?,?,?)",
                                (release_id, sha(encoded.encode()), encoded, canonical(metrics(rows))))
                self.db.execute("INSERT INTO active VALUES(1,?)", (release_id,))
            for key, reason in protected_holds.items():
                self.db.execute("INSERT INTO holds VALUES(?,?) ON CONFLICT(identity) DO NOTHING", (key, reason))
        return metrics(rows)

    def ingest(self, batch_id, expected_parent, rows, *, qualification, destinations):
        """All changes are one SQLite transaction. Holds exclude incoming identities.

        Qualification is bound to the exact source-output hash. A schema-valid
        provider response alone is never sufficient. Required-field loss aborts
        the batch. Same-ID differences quarantine the incoming version only.
        """
        encoded = canonical(rows)
        batch_sha = sha(encoded.encode())
        required_proofs = ("source_identity_verified", "own_product_verified",
                           "source_date_verified", "importer_first_and_replay_passed",
                           "historical_holds_reconciled")
        if (qualification.get("rows_sha256") != batch_sha or
                any(qualification.get(k) is not True for k in required_proofs) or
                not re.fullmatch(r"[a-f0-9]{64}", qualification.get("proof_manifest_sha256", ""))):
            raise ValueError("SOURCE_QUALIFICATION_REQUIRED")
        if not batch_id or not destinations or len(set(destinations)) != len(destinations):
            raise ValueError("BATCH_AND_UNIQUE_DESTINATIONS_REQUIRED")
        for row in rows:
            validate_row(row)
            if row["Retailer"] not in RETAILERS:
                raise ValueError("OUT_OF_SCOPE_RETAILER")
        try:
            self.db.execute("BEGIN IMMEDIATE")
            prior = self.db.execute("SELECT sha,result FROM receipts WHERE batch=?", (batch_id,)).fetchone()
            if prior:
                if prior[0] != batch_sha:
                    raise ValueError("BATCH_ID_REUSED_WITH_DIFFERENT_CONTENT")
                self.db.rollback()
                return dict(json.loads(prior[1]), replay=True)
            if self.active() != expected_parent:
                raise ValueError("STALE_BASELINE")
            # A publication interrupted after one destination must be reconciled
            # before another batch can fork the same accepted parent.
            if self.db.execute("SELECT 1 FROM releases WHERE parent=? AND id!=? LIMIT 1",
                               (expected_parent, self.active())).fetchone():
                raise ValueError("PRIOR_RELEASE_REQUIRES_RECONCILIATION")
            base = self.rows(expected_parent)
            index = {r["ObservationKey"]: r for r in base}
            held = {r[0] for r in self.db.execute("SELECT identity FROM holds")}
            incoming = {}
            conflicts = set()
            excluded = []
            duplicates = 0
            for row in rows:
                key = row["ObservationKey"]
                if key in held:
                    excluded.append({"identity": key, "reason": "EXISTING_HOLD"})
                elif key in index:
                    if canonical(index[key]) == canonical(row):
                        duplicates += 1
                    else:
                        excluded.append({"identity": key, "reason": "SAME_ID_CONTENT_CONFLICT"})
                elif key in incoming and canonical(incoming[key]) != canonical(row):
                    conflicts.add(key)
                elif key in incoming:
                    duplicates += 1
                else:
                    incoming[key] = row
            for key in conflicts:
                incoming.pop(key)
                excluded.append({"identity": key, "reason": "INCOMING_ID_CONFLICT"})
            for item in excluded:
                self.db.execute("INSERT INTO holds VALUES(?,?) ON CONFLICT(identity) DO NOTHING",
                                (item["identity"], item["reason"]))
            additions = list(incoming.values())
            new_rows = base + additions
            new_id = expected_parent if not additions else "weekly-" + sha(
                (expected_parent + ":" + batch_id + ":" + batch_sha).encode())[:24]
            if additions:
                value = canonical(new_rows)
                self.db.execute("INSERT INTO releases VALUES(?,?,?,?,?)", (new_id, expected_parent,
                    sha(value.encode()), value, canonical(metrics(new_rows))))
                for destination in destinations:
                    self.db.execute("INSERT INTO outbox VALUES(?,?,'pending',NULL)", (new_id, destination))
            result = {"release": new_id, "parent": expected_parent, "added": len(additions),
                      "duplicates": duplicates, "quarantine": excluded, "metrics": metrics(new_rows),
                      "active_release_unchanged_until_all_destinations_verified": True}
            self.db.execute("INSERT INTO receipts VALUES(?,?,?,?)",
                            (batch_id, batch_sha, new_id, canonical(result)))
            self.db.commit()
            return result
        except Exception:
            self.db.rollback()
            raise

    def envelope(self, release):
        rows = self.rows(release)
        return {"schema_version": 1, "release": release, "sha256": sha(canonical(rows).encode()),
                "expected_rows": len(rows), "metrics": metrics(rows), "rows": rows}

    def publish(self, release, destination, adapter):
        item = self.db.execute("SELECT state FROM outbox WHERE release_id=? AND destination=?",
                               (release, destination)).fetchone()
        if not item:
            raise ValueError("PUBLICATION_NOT_PLANNED")
        if item[0] == "verified":
            return {"status": "already_verified"}
        envelope = self.envelope(release)
        # Reconcile before any retry: a timeout may have occurred after upload.
        if not adapter.verify(envelope):
            if item[0] == "dispatching":
                raise ValueError("PUBLICATION_OUTCOME_UNKNOWN_RECONCILE_BEFORE_RETRY")
            with self.db:
                self.db.execute("UPDATE outbox SET state='dispatching' WHERE release_id=? AND destination=?",
                                (release, destination))
            adapter.put(envelope, idempotency_key=release)
            if not adapter.verify(envelope):
                raise ValueError("DESTINATION_POSTFLIGHT_FAILED")
        receipt = canonical({"release": release, "sha256": envelope["sha256"], "metrics": envelope["metrics"]})
        with self.db:
            self.db.execute("UPDATE outbox SET state='verified',receipt=? WHERE release_id=? AND destination=?",
                            (receipt, release, destination))
        return {"status": "verified"}

    def activate(self, release):
        """Compare-and-swap only after every required sink independently verifies."""
        with self.db:
            row = self.db.execute("SELECT parent FROM releases WHERE id=?", (release,)).fetchone()
            if not row:
                raise ValueError("RELEASE_NOT_FOUND")
            if self.active() == release:
                return
            sinks = list(self.db.execute("SELECT state FROM outbox WHERE release_id=?", (release,)))
            if not sinks or any(s[0] != "verified" for s in sinks):
                raise ValueError("ALL_DESTINATION_POSTFLIGHTS_REQUIRED")
            changed = self.db.execute("UPDATE active SET release_id=? WHERE singleton=1 AND release_id=?",
                                      (release, row[0])).rowcount
            if changed != 1:
                raise ValueError("STALE_BASELINE")
