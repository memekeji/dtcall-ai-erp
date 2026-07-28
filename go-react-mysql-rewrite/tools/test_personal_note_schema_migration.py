from pathlib import Path
import unittest


class PersonalNoteSchemaMigrationTests(unittest.TestCase):
    def test_note_table_preserves_privacy_and_search_fields(self):
        sql = (Path(__file__).resolve().parents[1] / "database" / "migrations" / "000007_personal_note.sql").read_text(encoding="utf-8")
        self.assertIn("CREATE TABLE IF NOT EXISTS personal_note", sql)
        self.assertIn("category VARCHAR(20) NOT NULL DEFAULT 'work'", sql)
        self.assertIn("is_private TINYINT(1) NOT NULL DEFAULT 1", sql)
        self.assertIn("KEY idx_personal_note_owner_updated (user_id, is_important, updated_at)", sql)
        self.assertIn("FOREIGN KEY (user_id) REFERENCES mimu_admin (id) ON DELETE CASCADE", sql)


if __name__ == "__main__":
    unittest.main()
