from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.database.migration_validation import (  # noqa: E402
    MIGRATION_005,
    validate_migration_005_file,
)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Statically validate migration 005 for one-batch SQL Server execution."
    )
    parser.add_argument("--file", type=Path, default=MIGRATION_005)
    args = parser.parse_args()

    result = validate_migration_005_file(args.file)
    print(
        json.dumps(
            {
                "migration": str(args.file),
                "structural_validation_passed": result.passed,
                "issues": list(result.issues),
                "azure_contacted": False,
                "writes_enabled": False,
                "live_sql_server_execution_still_required": True,
            },
            indent=2,
        )
    )
    return 0 if result.passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
