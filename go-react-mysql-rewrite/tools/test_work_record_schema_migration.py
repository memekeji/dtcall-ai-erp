from pathlib import Path
import unittest


class WorkRecordSchemaMigrationTests(unittest.TestCase):
    def test_work_record_table_preserves_fields_and_owner_indexes(self):
        migration = Path(__file__).resolve().parents[1] / "database" / "migrations" / "000005_personal_work_record.sql"
        sql = migration.read_text(encoding="utf-8")

        self.assertIn("CREATE TABLE IF NOT EXISTS personal_work_record", sql)
        self.assertIn("work_type VARCHAR(20) NOT NULL DEFAULT 'daily'", sql)
        self.assertIn("work_date DATE NOT NULL", sql)
        self.assertIn("duration DECIMAL(8,2) NOT NULL", sql)
        self.assertIn("KEY idx_personal_work_record_owner_date (user_id, work_date, start_time)", sql)
        self.assertIn("FOREIGN KEY (user_id) REFERENCES mimu_admin (id) ON DELETE CASCADE", sql)
        self.assertIn("FOREIGN KEY (department_id) REFERENCES department_department (id) ON DELETE SET NULL", sql)


if __name__ == "__main__":
    unittest.main()
