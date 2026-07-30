CREATE TABLE IF NOT EXISTS personal_work_record (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  title VARCHAR(200) NOT NULL,
  content TEXT NOT NULL,
  work_type VARCHAR(20) NOT NULL DEFAULT 'daily',
  work_date DATE NOT NULL,
  start_time TIME NOT NULL,
  end_time TIME NOT NULL,
  duration DECIMAL(8,2) NOT NULL,
  progress INT NOT NULL DEFAULT 0,
  difficulty INT NOT NULL DEFAULT 3,
  result TEXT NOT NULL,
  problem TEXT NOT NULL,
  next_plan TEXT NOT NULL,
  user_id BIGINT UNSIGNED NOT NULL,
  department_id BIGINT UNSIGNED NULL,
  created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  updated_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
  PRIMARY KEY (id),
  KEY idx_personal_work_record_owner_date (user_id, work_date, start_time),
  KEY idx_personal_work_record_owner_type (user_id, work_type, work_date),
  KEY idx_personal_work_record_department (department_id),
  CONSTRAINT fk_personal_work_record_user
    FOREIGN KEY (user_id) REFERENCES mimu_admin (id) ON DELETE CASCADE,
  CONSTRAINT fk_personal_work_record_department
    FOREIGN KEY (department_id) REFERENCES department_department (id) ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
