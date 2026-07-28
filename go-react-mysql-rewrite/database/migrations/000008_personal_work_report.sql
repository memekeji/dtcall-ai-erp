CREATE TABLE IF NOT EXISTS personal_work_report (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  title VARCHAR(200) NOT NULL,
  report_type VARCHAR(20) NOT NULL,
  report_date DATE NOT NULL,
  summary TEXT NOT NULL,
  completed_work TEXT NOT NULL,
  next_work TEXT NOT NULL,
  problems TEXT NOT NULL,
  suggestions TEXT NOT NULL,
  attachments TEXT NOT NULL,
  user_id BIGINT UNSIGNED NOT NULL,
  department_id BIGINT UNSIGNED NULL,
  is_submitted TINYINT(1) NOT NULL DEFAULT 0,
  submitted_at DATETIME(6) NULL,
  created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  updated_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
  PRIMARY KEY (id),
  KEY idx_work_report_owner_date (user_id, report_date),
  KEY idx_work_report_department (department_id),
  CONSTRAINT fk_work_report_user FOREIGN KEY (user_id) REFERENCES mimu_admin (id) ON DELETE CASCADE,
  CONSTRAINT fk_work_report_department FOREIGN KEY (department_id) REFERENCES department_department (id) ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE IF NOT EXISTS personal_work_report_recipient_users (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  workreport_id BIGINT UNSIGNED NOT NULL,
  admin_id BIGINT UNSIGNED NOT NULL,
  PRIMARY KEY (id),
  UNIQUE KEY uniq_work_report_recipient (workreport_id, admin_id),
  KEY idx_work_report_recipient_admin (admin_id),
  CONSTRAINT fk_work_report_recipient_report FOREIGN KEY (workreport_id) REFERENCES personal_work_report (id) ON DELETE CASCADE,
  CONSTRAINT fk_work_report_recipient_admin FOREIGN KEY (admin_id) REFERENCES mimu_admin (id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
