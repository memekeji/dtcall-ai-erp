from __future__ import annotations

import argparse
import json
import re
from pathlib import Path


MODEL_PATTERN = re.compile(r"^\s*class\s+\w+\s*\([^)]*models\.Model[^)]*\)\s*:", re.MULTILINE)
ROUTE_PATTERN = re.compile(r"\b(?:path|re_path)\s*\(")


def count_files(root: Path, pattern: str) -> int:
    return sum(1 for _ in root.glob(pattern))


def count_matches(paths: list[Path], pattern: re.Pattern[str]) -> int:
    total = 0
    for path in paths:
        try:
            total += len(pattern.findall(path.read_text(encoding="utf-8", errors="ignore")))
        except OSError:
            continue
    return total


def build_inventory(project_root: Path) -> dict[str, object]:
    apps_root = project_root / "apps"
    app_python_files = [
        path
        for path in apps_root.glob("**/*.py")
        if "migrations" not in path.parts and "__pycache__" not in path.parts
    ]
    model_files = [
        path
        for path in app_python_files
        if MODEL_PATTERN.search(path.read_text(encoding="utf-8", errors="ignore"))
    ]
    url_files = list(apps_root.glob("*/urls.py")) + list(apps_root.glob("*/api_urls.py")) + [project_root / "dtcall" / "urls.py"]

    modules = sorted(path.name for path in apps_root.iterdir() if path.is_dir() and not path.name.startswith("__"))

    return {
        "modules": modules,
        "module_count": len(modules),
        "template_count": count_files(project_root / "templates", "**/*.html"),
        "model_source_file_count": len(model_files),
        "model_class_count": count_matches(model_files, MODEL_PATTERN),
        "route_file_count": len([path for path in url_files if path.exists()]),
        "route_declaration_count": count_matches([path for path in url_files if path.exists()], ROUTE_PATTERN),
        "migration_file_count": count_files(apps_root, "*/migrations/[0-9]*.py"),
        "test_file_count": count_files(apps_root, "**/test*.py"),
        "management_command_count": count_files(apps_root, "*/management/commands/*.py"),
        "middleware_file_count": count_files(apps_root, "*/middleware/*.py"),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Inventory the current Django DTCall project.")
    parser.add_argument("--project-root", default="..", help="Path to the existing project root.")
    args = parser.parse_args()

    root = Path(args.project_root).resolve()
    print(json.dumps(build_inventory(root), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
