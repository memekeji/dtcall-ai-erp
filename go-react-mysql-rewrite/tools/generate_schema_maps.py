from __future__ import annotations

import argparse
import json
from collections import defaultdict
from pathlib import Path
from typing import Any


def load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def render_schema_map(module: str, models: list[dict[str, Any]]) -> str:
    lines = [
        f"# {module} Schema Map",
        "",
        "## Django Sources",
        "",
    ]

    if models:
        for model in models:
            lines.append(f"- `{model['class_name']}`: `{model['file']}:{model['line']}`")
    else:
        lines.append("- No active Django model classes detected in inventory.")

    lines.extend(
        [
            "",
            "## MySQL Target Tables",
            "",
            "- [ ] Define table names and primary keys.",
            "- [ ] Preserve legacy IDs where rows already exist.",
            "- [ ] Convert fields using `00-global-mapping-rules.md`.",
            "- [ ] Add indexes and constraints after import order is verified.",
            "",
            "## Data Import Order",
            "",
            "- [ ] List prerequisite modules.",
            "- [ ] List source tables.",
            "- [ ] List target tables.",
            "- [ ] Document row count parity checks.",
            "",
            "## Verification Evidence",
            "",
            "- [ ] Schema migration applied to empty MySQL.",
            "- [ ] Data import completed.",
            "- [ ] Row counts match source.",
            "- [ ] API regression passed.",
            "- [ ] React page parity passed.",
            "- [ ] Permission parity passed.",
            "",
        ]
    )
    return "\n".join(lines)


def write_schema_maps(inventory_dir: Path, output_dir: Path) -> None:
    modules = load_json(inventory_dir / "modules.json")
    models = load_json(inventory_dir / "models.json")

    by_module: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for model in models:
        by_module[str(model["module"])].append(model)

    output_dir.mkdir(parents=True, exist_ok=True)
    for module in modules:
        module_models = sorted(by_module[str(module)], key=lambda item: (item["file"], item["line"]))
        (output_dir / f"{module}.md").write_text(render_schema_map(str(module), module_models), encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate per-module schema map files from inventory artifacts.")
    parser.add_argument("--inventory-dir", required=True)
    parser.add_argument("--output-dir", required=True)
    args = parser.parse_args()

    write_schema_maps(Path(args.inventory_dir).resolve(), Path(args.output_dir).resolve())


if __name__ == "__main__":
    main()
