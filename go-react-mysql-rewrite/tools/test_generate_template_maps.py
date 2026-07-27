from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from generate_template_maps import write_template_maps


class GenerateTemplateMapsTests(unittest.TestCase):
    def test_writes_template_maps_grouped_by_directory(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            inventory_dir = root / "inventory"
            output_dir = root / "template-map"
            inventory_dir.mkdir()

            (inventory_dir / "templates.json").write_text(
                json.dumps(["customer/list.html", "login.html"], ensure_ascii=False),
                encoding="utf-8",
            )

            write_template_maps(inventory_dir, output_dir)

            customer_doc = (output_dir / "customer.md").read_text(encoding="utf-8")
            root_doc = (output_dir / "_root.md").read_text(encoding="utf-8")

            self.assertIn("# customer Template Map", customer_doc)
            self.assertIn("customer/list.html", customer_doc)
            self.assertIn("# Root Template Map", root_doc)
            self.assertIn("login.html", root_doc)


if __name__ == "__main__":
    unittest.main()
