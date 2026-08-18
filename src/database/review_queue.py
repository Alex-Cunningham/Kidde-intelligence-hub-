from __future__ import annotations

import json
from collections.abc import Callable
from datetime import datetime, timezone
from typing import Any

from config.settings import Settings
from src.database.connection import AzureSqlConnectionFactory


class ReviewQueueError(RuntimeError):
    pass


class QueueItemNotFound(ReviewQueueError):
    pass


class FamilyCodeNotFound(ReviewQueueError):
    pass


class ReviewResolutionConflict(ReviewQueueError):
    pass


_LIST_COLUMNS = (
    "queue_id",
    "queue_type",
    "entity_type",
    "entity_reference",
    "status",
    "priority",
    "reason",
    "listing_id",
    "product_id",
    "product_name",
    "listing_title",
    "source_product_id",
    "product_model_number",
    "sku_model_number",
    "manufacturer_sku",
    "manufacturer_product_line",
    "source",
    "brand",
    "created_at",
    "updated_at",
    "existing_family_code",
    "existing_family_name",
    "existing_family_mapping_status",
    "existing_family_membership_type",
)

_DETAIL_COLUMNS = _LIST_COLUMNS + (
    "assigned_to",
    "assigned_at",
    "reviewed_at",
    "notes",
    "listing_url",
)


class ReviewQueueRepository:
    def __init__(self, clock: Callable[[], datetime] | None = None) -> None:
        self.clock = clock or (lambda: datetime.now(timezone.utc))

    def list_items(
        self,
        cursor,
        *,
        status: str | None = None,
        queue_type: str | None = None,
        entity_type: str | None = None,
        source: str | None = None,
        priority: int | None = None,
    ) -> list[dict[str, Any]]:
        where: list[str] = []
        parameters: list[Any] = []
        for clause, value in (
            ("q.queue_status = ?", status),
            ("q.queue_type = ?", queue_type),
            ("q.entity_type = ?", entity_type),
            ("ds.source_name = ?", source),
            ("q.priority = ?", priority),
        ):
            if value is not None:
                where.append(clause)
                parameters.append(value)
        query = _queue_select(_LIST_COLUMNS) + (
            "\nWHERE " + " AND ".join(where) if where else ""
        ) + "\nORDER BY q.priority, q.created_at, q.manual_review_queue_id"
        rows = cursor.execute(query, *parameters).fetchall()
        return [_render_row(row, _LIST_COLUMNS) for row in rows]

    def show_item(self, cursor, queue_id: int) -> dict[str, Any]:
        row = cursor.execute(
            _queue_select(_DETAIL_COLUMNS) + "\nWHERE q.manual_review_queue_id = ?",
            queue_id,
        ).fetchone()
        if row is None:
            raise QueueItemNotFound(f"manual-review queue item {queue_id} was not found")
        item = _render_row(row, _DETAIL_COLUMNS)
        item["context"] = _parse_notes(item.pop("notes", None))
        item["family_memberships"] = self._family_memberships(
            cursor, item.get("product_id")
        )
        return item

    def approve_family(
        self,
        cursor,
        queue_id: int,
        family_code: str,
        reviewer: str,
        note: str | None = None,
    ) -> dict[str, Any]:
        item = self._locked_item(cursor, queue_id)
        if item["queue_type"] != "product_mapping":
            raise ReviewResolutionConflict(
                f"queue item {queue_id} has type {item['queue_type']!r}, not 'product_mapping'"
            )
        if item["status"] == "dismissed":
            raise ReviewResolutionConflict(
                f"queue item {queue_id} is dismissed; reopen it before approval"
            )
        listing = self._resolve_listing(cursor, item)
        family_rows = cursor.execute(
            """
            SELECT product_family_id, family_code, family_name
            FROM dbo.product_families WITH (UPDLOCK, HOLDLOCK)
            WHERE brand_id = ? AND family_code = ?
            """,
            listing["brand_id"],
            family_code,
        ).fetchall()
        if not family_rows:
            raise FamilyCodeNotFound(
                f"existing family code {family_code!r} was not found for product brand"
            )
        if len(family_rows) != 1:
            raise ReviewResolutionConflict(
                f"family code {family_code!r} did not resolve uniquely for product brand"
            )
        family_id, resolved_code, family_name = family_rows[0]
        family_id = int(family_id)
        memberships = cursor.execute(
            """
            SELECT pfm.product_family_membership_id, pfm.product_family_id, pf.family_code,
                   pf.family_name, pfm.membership_type, pfm.mapping_status
            FROM dbo.product_family_memberships AS pfm WITH (UPDLOCK, HOLDLOCK)
            INNER JOIN dbo.product_families AS pf
                ON pf.product_family_id = pfm.product_family_id
            WHERE pfm.product_id = ?
            """,
            listing["product_id"],
        ).fetchall()
        conflicting = [
            row
            for row in memberships
            if int(row[1]) != family_id
            and str(row[4]) == "primary"
            and str(row[5]) in {"candidate", "confirmed", "needs_review"}
        ]
        if conflicting:
            names = ", ".join(str(row[3]) for row in conflicting)
            raise ReviewResolutionConflict(
                f"product already has a conflicting primary family mapping: {names}"
            )
        existing = next((row for row in memberships if int(row[1]) == family_id), None)
        mapping_note = _mapping_note(queue_id, reviewer, note)
        if existing and str(existing[5]) == "rejected":
            raise ReviewResolutionConflict(
                f"family {family_name!s} was previously rejected for this product"
            )
        if existing and str(existing[4]) == "primary" and str(existing[5]) == "confirmed":
            membership_id = int(existing[0])
            membership_action = "reused"
        elif existing:
            membership_id = int(existing[0])
            cursor.execute(
                """
                UPDATE dbo.product_family_memberships
                SET membership_type = 'primary', mapping_status = 'confirmed',
                    confidence_score = 1.0000, mapping_notes = ?, provenance_source_id = ?,
                    provenance_url = ?, mapped_by = ?, reviewed_at = SYSUTCDATETIME(),
                    updated_at = SYSUTCDATETIME()
                WHERE product_family_membership_id = ?
                """,
                mapping_note,
                listing["source_id"],
                listing["listing_url"],
                reviewer,
                membership_id,
            )
            membership_action = "confirmed_existing"
        else:
            row = cursor.execute(
                """
                SET NOCOUNT ON;
                INSERT INTO dbo.product_family_memberships
                    (product_id, product_family_id, membership_type, mapping_status,
                     confidence_score, mapping_notes, provenance_source_id, provenance_url,
                     mapped_by, reviewed_at)
                VALUES (?, ?, 'primary', 'confirmed', 1.0000, ?, ?, ?, ?, SYSUTCDATETIME());
                SELECT CAST(SCOPE_IDENTITY() AS BIGINT);
                """,
                listing["product_id"],
                family_id,
                mapping_note,
                listing["source_id"],
                listing["listing_url"],
                reviewer,
            ).fetchone()
            membership_id = int(row[0])
            membership_action = "created"
        history = self._append_history(
            item["notes"],
            {
                "action": "approve_family",
                "reviewer": reviewer,
                "note": note,
                "family_code": str(resolved_code),
                "family_name": str(family_name),
                "membership_id": membership_id,
                "membership_action": membership_action,
            },
        )
        self._update_queue_resolution(
            cursor, queue_id, "resolved", reviewer, history, reviewed=True
        )
        return {
            "queue_id": queue_id,
            "status": "resolved",
            "product_id": listing["product_id"],
            "listing_id": listing["listing_id"],
            "family_code": str(resolved_code),
            "family_name": str(family_name),
            "membership_id": membership_id,
            "membership_action": membership_action,
            "reviewer": reviewer,
        }

    def dismiss(
        self, cursor, queue_id: int, reviewer: str, note: str
    ) -> dict[str, Any]:
        item = self._locked_item(cursor, queue_id)
        if item["status"] == "resolved":
            raise ReviewResolutionConflict(
                f"queue item {queue_id} is resolved; reopen it before changing disposition"
            )
        action = "dismiss_reused" if item["status"] == "dismissed" else "dismiss"
        history = self._append_history(
            item["notes"], {"action": action, "reviewer": reviewer, "note": note}
        )
        self._update_queue_resolution(
            cursor, queue_id, "dismissed", reviewer, history, reviewed=True
        )
        return {"queue_id": queue_id, "status": "dismissed", "reviewer": reviewer}

    def reopen(
        self, cursor, queue_id: int, reviewer: str, note: str | None = None
    ) -> dict[str, Any]:
        item = self._locked_item(cursor, queue_id)
        action = "reopen_reused" if item["status"] == "new" else "reopen"
        history = self._append_history(
            item["notes"], {"action": action, "reviewer": reviewer, "note": note}
        )
        cursor.execute(
            """
            UPDATE dbo.manual_review_queue
            SET queue_status = 'new', assigned_to = NULL, assigned_at = NULL,
                reviewed_at = NULL, notes = ?, updated_at = SYSUTCDATETIME()
            WHERE manual_review_queue_id = ?
            """,
            json.dumps(history, ensure_ascii=False),
            queue_id,
        )
        return {"queue_id": queue_id, "status": "new", "reviewer": reviewer}

    def _locked_item(self, cursor, queue_id: int) -> dict[str, Any]:
        row = cursor.execute(
            """
            SELECT q.manual_review_queue_id, q.queue_type, q.queue_status, q.entity_type,
                   q.entity_reference, q.listing_id, q.notes,
                   pl.product_id, pl.source_id, pl.listing_url, p.brand_id
            FROM dbo.manual_review_queue AS q WITH (UPDLOCK, HOLDLOCK)
            LEFT JOIN dbo.product_listings AS pl ON pl.listing_id = q.listing_id
            LEFT JOIN dbo.products AS p ON p.product_id = pl.product_id
            WHERE q.manual_review_queue_id = ?
            """,
            queue_id,
        ).fetchone()
        if row is None:
            raise QueueItemNotFound(f"manual-review queue item {queue_id} was not found")
        return _row_dict(
            row,
            (
                "queue_id",
                "queue_type",
                "status",
                "entity_type",
                "entity_reference",
                "listing_id",
                "notes",
                "product_id",
                "source_id",
                "listing_url",
                "brand_id",
            ),
        )

    def _resolve_listing(self, cursor, item: dict[str, Any]) -> dict[str, Any]:
        if item.get("listing_id") and item.get("product_id") and item.get("brand_id"):
            return {
                key: item[key]
                for key in ("listing_id", "product_id", "source_id", "listing_url", "brand_id")
            }
        context = _parse_notes(item.get("notes"))
        context_url = context.get("url") if isinstance(context, dict) else None
        rows = cursor.execute(
            """
            SELECT pl.listing_id, pl.product_id, pl.source_id, pl.listing_url, p.brand_id
            FROM dbo.product_listings AS pl WITH (UPDLOCK, HOLDLOCK)
            INNER JOIN dbo.products AS p ON p.product_id = pl.product_id
            WHERE (? IS NOT NULL AND pl.source_product_id = ?)
               OR (? IS NOT NULL AND pl.listing_url = ?)
            """,
            item.get("entity_reference"),
            item.get("entity_reference"),
            context_url,
            context_url,
        ).fetchall()
        unique = {tuple(row) for row in rows}
        if len(unique) != 1:
            raise ReviewResolutionConflict(
                f"queue item {item['queue_id']} did not resolve to exactly one existing listing"
            )
        return _row_dict(
            next(iter(unique)),
            ("listing_id", "product_id", "source_id", "listing_url", "brand_id"),
        )

    def _family_memberships(self, cursor, product_id: Any) -> list[dict[str, Any]]:
        if product_id is None:
            return []
        rows = cursor.execute(
            """
            SELECT pfm.product_family_membership_id, pf.family_code, pf.family_name,
                   pfm.membership_type, pfm.mapping_status, pfm.confidence_score,
                   pfm.mapping_notes, pfm.mapped_by, pfm.mapped_at, pfm.reviewed_at
            FROM dbo.product_family_memberships AS pfm
            INNER JOIN dbo.product_families AS pf
                ON pf.product_family_id = pfm.product_family_id
            WHERE pfm.product_id = ?
            ORDER BY CASE pfm.membership_type WHEN 'primary' THEN 0 ELSE 1 END,
                     pf.family_name
            """,
            product_id,
        ).fetchall()
        columns = (
            "membership_id",
            "family_code",
            "family_name",
            "membership_type",
            "mapping_status",
            "confidence_score",
            "mapping_notes",
            "mapped_by",
            "mapped_at",
            "reviewed_at",
        )
        return [_render_row(row, columns) for row in rows]

    def _append_history(self, notes: Any, event: dict[str, Any]) -> dict[str, Any]:
        payload = _parse_notes(notes)
        history = payload.get("review_history")
        if not isinstance(history, list):
            history = []
        event = dict(event)
        event["at"] = self.clock().astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
        history.append(event)
        payload["review_history"] = history
        return payload

    @staticmethod
    def _update_queue_resolution(
        cursor,
        queue_id: int,
        status: str,
        reviewer: str,
        notes: dict[str, Any],
        *,
        reviewed: bool,
    ) -> None:
        cursor.execute(
            """
            UPDATE dbo.manual_review_queue
            SET queue_status = ?, assigned_to = ?,
                assigned_at = COALESCE(assigned_at, SYSUTCDATETIME()),
                reviewed_at = CASE WHEN ? = 1 THEN SYSUTCDATETIME() ELSE reviewed_at END,
                notes = ?, updated_at = SYSUTCDATETIME()
            WHERE manual_review_queue_id = ?
            """,
            status,
            reviewer,
            1 if reviewed else 0,
            json.dumps(notes, ensure_ascii=False),
            queue_id,
        )


class ReviewQueueService:
    def __init__(
        self,
        settings: Settings,
        repository: ReviewQueueRepository | None = None,
        connection_factory: AzureSqlConnectionFactory | None = None,
    ) -> None:
        self.settings = settings
        self.repository = repository or ReviewQueueRepository()
        self.connection_factory = connection_factory or AzureSqlConnectionFactory(settings)

    def list_items(self, **filters: Any) -> list[dict[str, Any]]:
        with self.connection_factory.connect() as connection:
            try:
                result = self.repository.list_items(connection.cursor(), **filters)
            finally:
                connection.rollback()
        return result

    def show_item(self, queue_id: int) -> dict[str, Any]:
        with self.connection_factory.connect() as connection:
            try:
                result = self.repository.show_item(connection.cursor(), queue_id)
            finally:
                connection.rollback()
        return result

    def approve_family(
        self, queue_id: int, family_code: str, reviewer: str, note: str | None = None
    ) -> dict[str, Any]:
        return self._mutate("approve_family", queue_id, family_code, reviewer, note)

    def dismiss(self, queue_id: int, reviewer: str, note: str) -> dict[str, Any]:
        return self._mutate("dismiss", queue_id, reviewer, note)

    def reopen(
        self, queue_id: int, reviewer: str, note: str | None = None
    ) -> dict[str, Any]:
        return self._mutate("reopen", queue_id, reviewer, note)

    def _mutate(self, operation: str, *args: Any) -> dict[str, Any]:
        if not self.settings.allow_azure_sql_writes:
            raise PermissionError(
                "Azure SQL writes are disabled. Set ALLOW_AZURE_SQL_WRITES=true only for an explicit review mutation."
            )
        with self.connection_factory.connect() as connection:
            try:
                result = getattr(self.repository, operation)(connection.cursor(), *args)
                connection.commit()
            except Exception:
                connection.rollback()
                raise
        return result


def _queue_select(columns: tuple[str, ...]) -> str:
    expressions = {
        "queue_id": "q.manual_review_queue_id",
        "queue_type": "q.queue_type",
        "entity_type": "q.entity_type",
        "entity_reference": "q.entity_reference",
        "status": "q.queue_status",
        "priority": "q.priority",
        "reason": "q.reason",
        "listing_id": "q.listing_id",
        "product_id": "p.product_id",
        "product_name": "p.product_name",
        "listing_title": "pl.listing_title",
        "source_product_id": "pl.source_product_id",
        "product_model_number": "p.model_number",
        "sku_model_number": "sku.model_number",
        "manufacturer_sku": "sku.manufacturer_sku",
        "manufacturer_product_line": (
            "CASE WHEN ISJSON(q.notes) = 1 THEN JSON_VALUE(q.notes, '$.manufacturer_product_line') END"
        ),
        "source": "ds.source_name",
        "brand": "b.brand_name",
        "created_at": "q.created_at",
        "updated_at": "q.updated_at",
        "existing_family_code": "family.family_code",
        "existing_family_name": "family.family_name",
        "existing_family_mapping_status": "family.mapping_status",
        "existing_family_membership_type": "family.membership_type",
        "assigned_to": "q.assigned_to",
        "assigned_at": "q.assigned_at",
        "reviewed_at": "q.reviewed_at",
        "notes": "q.notes",
        "listing_url": "pl.listing_url",
    }
    selected = ",\n       ".join(f"{expressions[column]} AS {column}" for column in columns)
    return f"""
SELECT {selected}
FROM dbo.manual_review_queue AS q
LEFT JOIN dbo.product_listings AS pl ON pl.listing_id = q.listing_id
LEFT JOIN dbo.products AS p ON p.product_id = pl.product_id
LEFT JOIN dbo.brands AS b ON b.brand_id = p.brand_id
LEFT JOIN dbo.data_sources AS ds ON ds.source_id = pl.source_id
OUTER APPLY
(
    SELECT TOP (1) ps.model_number, ps.manufacturer_sku
    FROM dbo.product_skus AS ps
    WHERE ps.product_id = p.product_id
    ORDER BY ps.is_active_record DESC, ps.product_sku_id
) AS sku
OUTER APPLY
(
    SELECT TOP (1) pf.family_code, pf.family_name, pfm.mapping_status, pfm.membership_type
    FROM dbo.product_family_memberships AS pfm
    INNER JOIN dbo.product_families AS pf ON pf.product_family_id = pfm.product_family_id
    WHERE pfm.product_id = p.product_id
    ORDER BY CASE pfm.membership_type WHEN 'primary' THEN 0 ELSE 1 END,
             CASE pfm.mapping_status WHEN 'confirmed' THEN 0 ELSE 1 END,
             pfm.product_family_membership_id
) AS family"""


def _row_dict(row: Any, columns: tuple[str, ...]) -> dict[str, Any]:
    return {column: row[index] for index, column in enumerate(columns)}


def _render_row(row: Any, columns: tuple[str, ...]) -> dict[str, Any]:
    return {key: _json_value(value) for key, value in _row_dict(row, columns).items()}


def _json_value(value: Any) -> Any:
    if isinstance(value, datetime):
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
    return value


def _parse_notes(value: Any) -> dict[str, Any]:
    if isinstance(value, dict):
        return dict(value)
    if isinstance(value, str) and value.strip():
        try:
            parsed = json.loads(value)
        except json.JSONDecodeError:
            return {"legacy_notes": value}
        if isinstance(parsed, dict):
            return parsed
        return {"legacy_notes": value}
    return {}


def _mapping_note(queue_id: int, reviewer: str, note: str | None) -> str:
    value = f"Human-approved from manual-review queue {queue_id} by {reviewer}"
    if note:
        value += f": {note}"
    return value[:2000]
