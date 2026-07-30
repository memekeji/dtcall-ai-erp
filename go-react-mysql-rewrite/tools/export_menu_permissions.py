from __future__ import annotations

import argparse
import ast
import json
from pathlib import Path


def extract_menu_permissions(source: Path) -> dict[str, str]:
    tree = ast.parse(source.read_text(encoding="utf-8"), filename=str(source))
    for node in tree.body:
        if not isinstance(node, ast.Assign):
            continue
        if any(isinstance(target, ast.Name) and target.id == "MENU_URL_TO_PERMISSION_MAP" for target in node.targets):
            value = ast.literal_eval(node.value)
            if not isinstance(value, dict) or not all(isinstance(key, str) and isinstance(item, (str, tuple, list)) for key, item in value.items()):
                raise ValueError("MENU_URL_TO_PERMISSION_MAP must be a string dictionary")
            result: dict[str, str] = {}
            for key, item in value.items():
                if isinstance(item, str):
                    result[key] = item
                elif item and all(isinstance(permission, str) for permission in item):
                    result[key] = item[0]
                else:
                    raise ValueError("MENU_URL_TO_PERMISSION_MAP must contain non-empty string permissions")
            return dict(sorted(result.items()))
    raise ValueError("MENU_URL_TO_PERMISSION_MAP was not found")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(extract_menu_permissions(args.source), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
