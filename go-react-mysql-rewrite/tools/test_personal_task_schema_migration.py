from pathlib import Path
import unittest


class PersonalTaskSchemaMigrationTests(unittest.TestCase):
    def test_task_table_preserves_schedule_and_hour_fields(self):
        sql = (Path(__file__).resolve().parents[1] / "database" / "migrations" / "000006_personal_task.sql").read_text(encoding="utf-8")
        self.assertIn("CREATE TABLE IF NOT EXISTS personal_task", sql)
        self.assertIn("due_date DATETIME(6) NULL", sql)
        self.assertIn("estimated_hours DECIMAL(8,2) NULL", sql)
        self.assertIn("actual_hours DECIMAL(8,2) NULL", sql)
        self.assertIn("KEY idx_personal_task_owner_status (user_id, status, priority, due_date)", sql)
        self.assertIn("FOREIGN KEY (user_id) REFERENCES mimu_admin (id) ON DELETE CASCADE", sql)


if __name__ == "__main__":
    unittest.main()
