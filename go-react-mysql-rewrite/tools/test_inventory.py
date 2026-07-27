from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from inventory import build_inventory, write_inventory_artifacts


class InventoryTests(unittest.TestCase):
    def test_inventory_exports_models_routes_templates_and_modules(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "apps" / "sample" / "migrations").mkdir(parents=True)
            (root / "apps" / "sample").mkdir(exist_ok=True)
            (root / "templates" / "sample").mkdir(parents=True)
            (root / "dtcall").mkdir()

            (root / "apps" / "sample" / "models.py").write_text(
                "from django.db import models\n\nclass Customer(models.Model):\n    pass\n",
                encoding="utf-8",
            )
            (root / "apps" / "sample" / "extra_models.py").write_text(
                "from django.db import models\n\nclass ExtraThing(TimeStampedMixin, models.Model):\n    pass\n",
                encoding="utf-8",
            )
            (root / "apps" / "sample" / "migrations" / "0001_initial.py").write_text(
                "from django.db import models\n\nclass Historical(models.Model):\n    pass\n",
                encoding="utf-8",
            )
            (root / "apps" / "sample" / "urls.py").write_text(
                "from django.urls import path\n\nurlpatterns = [path('customers/', view, name='customers')]\n",
                encoding="utf-8",
            )
            (root / "dtcall" / "urls.py").write_text(
                "from django.urls import include, path\n\nurlpatterns = [path('sample/', include('apps.sample.urls'))]\n",
                encoding="utf-8",
            )
            (root / "templates" / "sample" / "list.html").write_text("<main></main>", encoding="utf-8")

            inventory = build_inventory(root)
            output_dir = root / "artifacts"
            write_inventory_artifacts(inventory, output_dir)

            summary = json.loads((output_dir / "summary.json").read_text(encoding="utf-8"))
            models = json.loads((output_dir / "models.json").read_text(encoding="utf-8"))
            routes = json.loads((output_dir / "routes.json").read_text(encoding="utf-8"))
            templates = json.loads((output_dir / "templates.json").read_text(encoding="utf-8"))

            self.assertEqual(summary["module_count"], 1)
            self.assertEqual(summary["model_class_count"], 2)
            self.assertEqual({model["class_name"] for model in models}, {"Customer", "ExtraThing"})
            self.assertEqual(len(routes), 2)
            self.assertEqual(templates, ["sample/list.html"])


if __name__ == "__main__":
    unittest.main()
