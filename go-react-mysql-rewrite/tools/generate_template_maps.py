from __future__ import annotations

import argparse
import json
from collections import defaultdict
from pathlib import Path


def template_group(template: str) -> str:
    parts = template.split("/")
    if len(parts) == 1:
        return "_root"
    return parts[0]


def render_template_map(group: str, templates: list[str]) -> str:
    title = "Root" if group == "_root" else group
    lines = [
        f"# {title} Template Map",
        "",
        "| Django Template | React Route/Page | Screenshot Parity | Notes |",
        "| --- | --- | --- | --- |",
    ]
    for template in templates:
        lines.append(f"| `{template}` | pending | pending | |")
    lines.append("")
    return "\n".join(lines)


def write_template_maps(inventory_dir: Path, output_dir: Path) -> None:
    templates = json.loads((inventory_dir / "templates.json").read_text(encoding="utf-8"))
    grouped: dict[str, list[str]] = defaultdict(list)
    for template in templates:
        grouped[template_group(str(template))].append(str(template))

    output_dir.mkdir(parents=True, exist_ok=True)
    for group, group_templates in sorted(grouped.items()):
        (output_dir / f"{group}.md").write_text(render_template_map(group, sorted(group_templates)), encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate template parity maps from inventory artifacts.")
    parser.add_argument("--inventory-dir", required=True)
    parser.add_argument("--output-dir", required=True)
    args = parser.parse_args()

    write_template_maps(Path(args.inventory_dir).resolve(), Path(args.output_dir).resolve())


if __name__ == "__main__":
    main()
