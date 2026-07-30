from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from generate_route_maps import write_route_maps


class GenerateRouteMapsTests(unittest.TestCase):
    def test_writes_module_and_global_route_maps(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            inventory_dir = root / "inventory"
            output_dir = root / "route-map"
            inventory_dir.mkdir()

            (inventory_dir / "routes.json").write_text(
                json.dumps(
                    [
                        {
                            "file": "apps/customer/urls.py",
                            "line": 10,
                            "declaration": "path('', views.CustomerListView.as_view(), name='customer_list'),",
                        },
                        {
                            "file": "dtcall/urls.py",
                            "line": 22,
                            "declaration": "path('customer/', include('apps.customer.urls', namespace='customer')),",
                        },
                    ],
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )

            write_route_maps(inventory_dir, output_dir)

            customer_doc = (output_dir / "customer.md").read_text(encoding="utf-8")
            global_doc = (output_dir / "_global.md").read_text(encoding="utf-8")

            self.assertIn("# customer Route Map", customer_doc)
            self.assertIn("apps/customer/urls.py:10", customer_doc)
            self.assertIn("# Global Route Map", global_doc)
            self.assertIn("dtcall/urls.py:22", global_doc)


if __name__ == "__main__":
    unittest.main()
