from pathlib import Path
import unittest

class WorkReportSchemaMigrationTests(unittest.TestCase):
    def test_report_and_recipient_tables_preserve_submission_workflow(self):
        sql=(Path(__file__).resolve().parents[1]/"database"/"migrations"/"000008_personal_work_report.sql").read_text(encoding="utf-8")
        self.assertIn("CREATE TABLE IF NOT EXISTS personal_work_report",sql)
        self.assertIn("is_submitted TINYINT(1) NOT NULL DEFAULT 0",sql)
        self.assertIn("CREATE TABLE IF NOT EXISTS personal_work_report_recipient_users",sql)
        self.assertIn("UNIQUE KEY uniq_work_report_recipient (workreport_id, admin_id)",sql)
        self.assertIn("FOREIGN KEY (workreport_id) REFERENCES personal_work_report (id) ON DELETE CASCADE",sql)

if __name__=="__main__": unittest.main()
