#!/usr/bin/env python3
from __future__ import annotations

import argparse
import getpass
import json
import logging
import os
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from config.settings import Settings  # noqa: E402
from src.database.review_queue import (  # noqa: E402
    FamilyCodeNotFound,
    QueueItemNotFound,
    ReviewQueueError,
    ReviewQueueService,
)


STATUSES = ("new", "assigned", "resolved", "dismissed")
MUTATION_COMMANDS = {"approve-family", "dismiss", "reopen"}


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Inspect and govern the Azure SQL manual-review queue"
    )
    parser.add_argument("--verbose", action="store_true")
    subparsers = parser.add_subparsers(dest="command", required=True)

    listing = subparsers.add_parser("list", help="List queue items read-only")
    listing.add_argument("--status", choices=STATUSES)
    listing.add_argument("--queue-type")
    listing.add_argument("--entity-type")
    listing.add_argument("--source")
    listing.add_argument("--priority", type=int, choices=range(1, 6))

    show = subparsers.add_parser("show", help="Show one queue item read-only")
    show.add_argument("--id", type=_positive_id, required=True)

    approve = subparsers.add_parser(
        "approve-family", help="Approve an existing family code for the linked product"
    )
    approve.add_argument("--id", type=_positive_id, required=True)
    approve.add_argument("--family-code", required=True)
    approve.add_argument("--reviewer")
    approve.add_argument("--note")

    dismiss = subparsers.add_parser(
        "dismiss", help="Dismiss an item without changing family membership"
    )
    dismiss.add_argument("--id", type=_positive_id, required=True)
    dismiss.add_argument("--reviewer")
    dismiss.add_argument("--note", required=True)

    reopen = subparsers.add_parser("reopen", help="Return an item to new/needs-review state")
    reopen.add_argument("--id", type=_positive_id, required=True)
    reopen.add_argument("--reviewer")
    reopen.add_argument("--note")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    settings = Settings.from_env()
    service = ReviewQueueService(settings)
    if args.command in MUTATION_COMMANDS and not settings.allow_azure_sql_writes:
        logging.error(
            "Review mutation blocked: the explicit mutation command also requires "
            "ALLOW_AZURE_SQL_WRITES=true"
        )
        return 3
    try:
        if args.command == "list":
            items = service.list_items(
                status=args.status,
                queue_type=args.queue_type,
                entity_type=args.entity_type,
                source=args.source,
                priority=args.priority,
            )
            result = {"read_only": True, "count": len(items), "items": items}
        elif args.command == "show":
            result = {"read_only": True, "item": service.show_item(args.id)}
        elif args.command == "approve-family":
            result = service.approve_family(
                args.id,
                args.family_code.strip(),
                _reviewer(args.reviewer),
                args.note,
            )
        elif args.command == "dismiss":
            result = service.dismiss(args.id, _reviewer(args.reviewer), args.note)
        else:
            result = service.reopen(args.id, _reviewer(args.reviewer), args.note)
    except PermissionError as exc:
        logging.error("Review mutation blocked: %s", exc)
        return 3
    except (QueueItemNotFound, FamilyCodeNotFound, ReviewQueueError) as exc:
        logging.error("Review command stopped safely: %s", exc)
        return 2
    except Exception as exc:
        logging.error("Review command failed: %s", exc)
        return 1
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


def _reviewer(value: str | None) -> str:
    reviewer = (value or os.getenv("REVIEWER_IDENTITY") or getpass.getuser()).strip()
    if not reviewer:
        raise ValueError("reviewer identity is required")
    return reviewer[:200]


def _positive_id(value: str) -> int:
    parsed = int(value)
    if parsed < 1:
        raise argparse.ArgumentTypeError("queue ID must be positive")
    return parsed


if __name__ == "__main__":
    raise SystemExit(main())
