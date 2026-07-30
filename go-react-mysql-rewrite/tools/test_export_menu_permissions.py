from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from export_menu_permissions import extract_menu_permissions


class ExportMenuPermissionsTests(unittest.TestCase):
    def test_extracts_literal_menu_permission_map(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "context_processors.py"
            source.write_text("MENU_URL_TO_PERMISSION_MAP = {'/home/': 'view_home'}\n", encoding="utf-8")
            self.assertEqual(extract_menu_permissions(source), {"/home/": "view_home"})

    def test_uses_first_permission_for_compound_menu_entry(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "context_processors.py"
            source.write_text("MENU_URL_TO_PERMISSION_MAP = {'/crm/fields/': ('view_field', 'view_source')}\n", encoding="utf-8")
            self.assertEqual(extract_menu_permissions(source), {"/crm/fields/": "view_field"})


if __name__ == "__main__":
    unittest.main()
