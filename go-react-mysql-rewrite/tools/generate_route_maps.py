from __future__ import annotations

import argparse
import json
from collections import defaultdict
from pathlib import Path
from typing import Any


def route_module(route: dict[str, Any]) -> str:
    parts = str(route["file"]).split("/")
    if len(parts) >= 3 and parts[0] == "apps":
        return parts[1]
    return "_global"


def render_route_map(module: str, routes: list[dict[str, Any]]) -> str:
    title = "Global" if module == "_global" else module
    lines = [
        f"# {title} Route Map",
        "",
        "| Source | Declaration | Rewrite Status | Notes |",
        "| --- | --- | --- | --- |",
    ]
    for route in routes:
        source = f"{route['file']}:{route['line']}"
        declaration = str(route["declaration"]).replace("|", "\\|")
        lines.append(f"| `{source}` | `{declaration}` | pending | |")
    lines.append("")
    return "\n".join(lines)


def write_route_maps(inventory_dir: Path, output_dir: Path) -> None:
    routes = json.loads((inventory_dir / "routes.json").read_text(encoding="utf-8"))
    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for route in routes:
        grouped[route_module(route)].append(route)

    output_dir.mkdir(parents=True, exist_ok=True)
    for module, module_routes in sorted(grouped.items()):
        sorted_routes = sorted(module_routes, key=lambda item: (item["file"], item["line"]))
        (output_dir / f"{module}.md").write_text(render_route_map(module, sorted_routes), encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate route parity maps from inventory artifacts.")
    parser.add_argument("--inventory-dir", required=True)
    parser.add_argument("--output-dir", required=True)
    args = parser.parse_args()

    write_route_maps(Path(args.inventory_dir).resolve(), Path(args.output_dir).resolve())


if __name__ == "__main__":
    main()
