from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from generate_schema_maps import write_schema_maps


class GenerateSchemaMapsTests(unittest.TestCase):
    def test_writes_one_schema_map_per_module(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            inventory_dir = root / "inventory"
            output_dir = root / "schema-map"
            inventory_dir.mkdir()

            (inventory_dir / "modules.json").write_text(
                json.dumps(["customer", "empty"], ensure_ascii=False),
                encoding="utf-8",
            )
            (inventory_dir / "models.json").write_text(
                json.dumps(
                    [
                        {
                            "module": "customer",
                            "file": "apps/customer/models.py",
                            "class_name": "Customer",
                            "line": 12,
                        }
                    ],
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )

            write_schema_maps(inventory_dir, output_dir)

            customer_doc = (output_dir / "customer.md").read_text(encoding="utf-8")
            empty_doc = (output_dir / "empty.md").read_text(encoding="utf-8")

            self.assertIn("# customer Schema Map", customer_doc)
            self.assertIn("Customer", customer_doc)
            self.assertIn("apps/customer/models.py:12", customer_doc)
            self.assertIn("No active Django model classes detected", empty_doc)


if __name__ == "__main__":
    unittest.main()
