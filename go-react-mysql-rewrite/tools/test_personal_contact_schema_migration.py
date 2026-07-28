from pathlib import Path
import unittest


class PersonalContactSchemaMigrationTests(unittest.TestCase):
    def test_contact_table_preserves_legacy_fields_and_owner_scope(self):
        migration = Path(__file__).resolve().parents[1] / "database" / "migrations" / "000004_personal_contact.sql"
        sql = migration.read_text(encoding="utf-8")

        self.assertIn("CREATE TABLE IF NOT EXISTS personal_contact", sql)
        self.assertIn("name VARCHAR(100) NOT NULL", sql)
        self.assertIn("email VARCHAR(254) NOT NULL DEFAULT ''", sql)
        self.assertIn("user_id BIGINT UNSIGNED NOT NULL", sql)
        self.assertIn("KEY idx_personal_contact_owner_name (user_id, is_important, name)", sql)
        self.assertIn("FOREIGN KEY (user_id) REFERENCES mimu_admin (id) ON DELETE CASCADE", sql)


if __name__ == "__main__":
    unittest.main()
