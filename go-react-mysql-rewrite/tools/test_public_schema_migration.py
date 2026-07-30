from pathlib import Path
import unittest


class PublicSchemaMigrationTests(unittest.TestCase):
    def test_public_base_data_tables_preserve_django_constraints(self):
        migration = Path(__file__).resolve().parents[1] / "database" / "migrations" / "000003_public_base_data.sql"
        sql = migration.read_text(encoding="utf-8")

        self.assertIn("CREATE TABLE IF NOT EXISTS basedata_region", sql)
        self.assertIn("UNIQUE KEY uniq_basedata_region_code (code)", sql)
        self.assertIn("FOREIGN KEY (parent_id) REFERENCES basedata_region (id) ON DELETE CASCADE", sql)
        self.assertIn("CREATE TABLE IF NOT EXISTS basedata_enterprise", sql)
        self.assertIn("UNIQUE KEY uniq_basedata_enterprise_code (code)", sql)
        self.assertIn("UNIQUE KEY uniq_basedata_enterprise_tax_number (tax_number)", sql)
        self.assertIn("registered_capital DECIMAL(15,2) NULL", sql)


if __name__ == "__main__":
    unittest.main()
