from __future__ import annotations

import argparse
import json
import re
from pathlib import Path


MODEL_PATTERN = re.compile(
    r"^\s*class\s+(?P<class_name>\w+)\s*\([^)]*models\.Model[^)]*\)\s*:",
    re.MULTILINE,
)
ROUTE_PATTERN = re.compile(r"\b(?:path|re_path)\s*\(")


def count_files(root: Path, pattern: str) -> int:
    return sum(1 for _ in root.glob(pattern))


def relative(path: Path, root: Path) -> str:
    return path.relative_to(root).as_posix()


def find_model_classes(paths: list[Path], project_root: Path) -> list[dict[str, object]]:
    models: list[dict[str, object]] = []
    for path in paths:
        try:
            text = path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        line_starts = [0]
        for match in re.finditer(r"\n", text):
            line_starts.append(match.end())
        for match in MODEL_PATTERN.finditer(text):
            line_number = sum(start <= match.start() for start in line_starts)
            models.append(
                {
                    "module": path.relative_to(project_root / "apps").parts[0],
                    "file": relative(path, project_root),
                    "class_name": match.group("class_name"),
                    "line": line_number,
                }
            )
    return sorted(models, key=lambda item: (str(item["file"]), int(item["line"])))


def find_routes(paths: list[Path], project_root: Path) -> list[dict[str, object]]:
    routes: list[dict[str, object]] = []
    for path in paths:
        try:
            lines = path.read_text(encoding="utf-8", errors="ignore").splitlines()
        except OSError:
            continue
        for index, line in enumerate(lines, start=1):
            if ROUTE_PATTERN.search(line):
                routes.append(
                    {
                        "file": relative(path, project_root),
                        "line": index,
                        "declaration": line.strip(),
                    }
                )
    return sorted(routes, key=lambda item: (str(item["file"]), int(item["line"])))


def summarize(inventory: dict[str, object]) -> dict[str, object]:
    return {
        "modules": inventory["modules"],
        "module_count": inventory["module_count"],
        "template_count": inventory["template_count"],
        "model_source_file_count": inventory["model_source_file_count"],
        "model_class_count": inventory["model_class_count"],
        "route_file_count": inventory["route_file_count"],
        "route_declaration_count": inventory["route_declaration_count"],
        "migration_file_count": inventory["migration_file_count"],
        "test_file_count": inventory["test_file_count"],
        "management_command_count": inventory["management_command_count"],
        "middleware_file_count": inventory["middleware_file_count"],
    }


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
    templates = sorted(relative(path, project_root / "templates") for path in (project_root / "templates").glob("**/*.html"))
    models = find_model_classes(model_files, project_root)
    routes = find_routes([path for path in url_files if path.exists()], project_root)

    return {
        "modules": modules,
        "module_count": len(modules),
        "templates": templates,
        "template_count": len(templates),
        "models": models,
        "model_source_file_count": len(model_files),
        "model_class_count": len(models),
        "routes": routes,
        "route_file_count": len([path for path in url_files if path.exists()]),
        "route_declaration_count": len(routes),
        "migration_file_count": count_files(apps_root, "*/migrations/[0-9]*.py"),
        "test_file_count": count_files(apps_root, "**/test*.py"),
        "management_command_count": count_files(apps_root, "*/management/commands/*.py"),
        "middleware_file_count": count_files(apps_root, "*/middleware/*.py"),
    }


def write_inventory_artifacts(inventory: dict[str, object], output_dir: Path) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    artifacts = {
        "summary.json": summarize(inventory),
        "modules.json": inventory["modules"],
        "templates.json": inventory["templates"],
        "models.json": inventory["models"],
        "routes.json": inventory["routes"],
    }
    for filename, payload in artifacts.items():
        (output_dir / filename).write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description="Inventory the current Django DTCall project.")
    parser.add_argument("--project-root", default="..", help="Path to the existing project root.")
    parser.add_argument("--output-dir", help="Optional directory for summary/modules/templates/models/routes JSON artifacts.")
    args = parser.parse_args()

    root = Path(args.project_root).resolve()
    inventory = build_inventory(root)
    if args.output_dir:
        write_inventory_artifacts(inventory, Path(args.output_dir).resolve())
    print(json.dumps(summarize(inventory), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
