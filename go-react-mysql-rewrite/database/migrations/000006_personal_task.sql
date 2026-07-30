CREATE TABLE IF NOT EXISTS personal_task (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  title VARCHAR(200) NOT NULL,
  description TEXT NOT NULL,
  priority INT NOT NULL DEFAULT 2,
  status VARCHAR(20) NOT NULL DEFAULT 'todo',
  due_date DATETIME(6) NULL,
  completed_at DATETIME(6) NULL,
  progress INT NOT NULL DEFAULT 0,
  estimated_hours DECIMAL(8,2) NULL,
  actual_hours DECIMAL(8,2) NULL,
  user_id BIGINT UNSIGNED NOT NULL,
  created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  updated_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
  PRIMARY KEY (id),
  KEY idx_personal_task_owner_status (user_id, status, priority, due_date),
  CONSTRAINT fk_personal_task_user
    FOREIGN KEY (user_id) REFERENCES mimu_admin (id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
