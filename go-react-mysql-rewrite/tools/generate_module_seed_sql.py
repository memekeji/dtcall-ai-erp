from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any


def sql_string(value: str) -> str:
    return "'" + value.replace("\\", "\\\\").replace("'", "''") + "'"


def render_seed_sql(modules: list[dict[str, Any]]) -> str:
    rows = []
    for module in sorted(modules, key=lambda item: (int(item["migrateRank"]), str(item["key"]))):
        rows.append(
            f"  ({sql_string(str(module['key']))}, {sql_string(str(module['legacyPath']))}, {int(module['migrateRank'])})"
        )

    return "\n".join(
        [
            "INSERT INTO rewrite_module_migration_status (module_key, legacy_path, migrate_rank)",
            "VALUES",
            ",\n".join(rows),
            "ON DUPLICATE KEY UPDATE",
            "  legacy_path = VALUES(legacy_path),",
            "  migrate_rank = VALUES(migrate_rank),",
            "  updated_at = CURRENT_TIMESTAMP(6);",
            "",
        ]
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate MySQL seed SQL for rewrite module migration status.")
    parser.add_argument("--modules-json", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()

    modules = json.loads(Path(args.modules_json).read_text(encoding="utf-8"))
    Path(args.output).write_text(render_seed_sql(modules), encoding="utf-8")


if __name__ == "__main__":
    main()
