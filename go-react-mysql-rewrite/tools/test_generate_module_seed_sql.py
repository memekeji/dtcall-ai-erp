from __future__ import annotations

import unittest

from generate_module_seed_sql import render_seed_sql


class GenerateModuleSeedSQLTests(unittest.TestCase):
    def test_renders_idempotent_seed_sql_for_modules(self) -> None:
        sql = render_seed_sql(
            [
                {"key": "customer", "legacyPath": "/customer/", "migrateRank": 3},
                {"key": "finance", "legacyPath": "/finance/", "migrateRank": 3},
            ]
        )

        self.assertIn("INSERT INTO rewrite_module_migration_status", sql)
        self.assertIn("('customer', '/customer/', 3)", sql)
        self.assertIn("('finance', '/finance/', 3)", sql)
        self.assertIn("ON DUPLICATE KEY UPDATE", sql)


if __name__ == "__main__":
    unittest.main()
