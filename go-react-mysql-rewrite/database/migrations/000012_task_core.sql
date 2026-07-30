CREATE TABLE IF NOT EXISTS task (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  title VARCHAR(255) NOT NULL,
  description TEXT NOT NULL,
  project_id BIGINT UNSIGNED NULL,
  assignee_id BIGINT UNSIGNED NULL,
  start_date DATE NULL,
  end_date DATE NULL,
  estimated_hours DECIMAL(10,2) NOT NULL DEFAULT 0,
  actual_hours DECIMAL(10,2) NOT NULL DEFAULT 0,
  status TINYINT UNSIGNED NOT NULL DEFAULT 1,
  priority TINYINT UNSIGNED NOT NULL DEFAULT 2,
  progress TINYINT UNSIGNED NOT NULL DEFAULT 0,
  creator_id BIGINT UNSIGNED NULL,
  create_time DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  update_time DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
  delete_time DATETIME(6) NULL,
  PRIMARY KEY (id),
  KEY idx_task_scope (creator_id, assignee_id, delete_time, create_time),
  KEY idx_task_project_status (project_id, status, delete_time),
  KEY idx_task_due (end_date, status),
  CONSTRAINT fk_task_assignee FOREIGN KEY (assignee_id) REFERENCES mimu_admin (id) ON DELETE SET NULL,
  CONSTRAINT fk_task_creator FOREIGN KEY (creator_id) REFERENCES mimu_admin (id) ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE IF NOT EXISTS task_participant (
  task_id BIGINT UNSIGNED NOT NULL,
  user_id BIGINT UNSIGNED NOT NULL,
  PRIMARY KEY (task_id, user_id),
  KEY idx_task_participant_user (user_id, task_id),
  CONSTRAINT fk_task_participant_task FOREIGN KEY (task_id) REFERENCES task (id) ON DELETE CASCADE,
  CONSTRAINT fk_task_participant_user FOREIGN KEY (user_id) REFERENCES mimu_admin (id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE IF NOT EXISTS work_hour (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  task_id BIGINT UNSIGNED NOT NULL,
  user_id BIGINT UNSIGNED NOT NULL,
  work_date DATE NOT NULL,
  hours DECIMAL(5,2) NOT NULL,
  description TEXT NOT NULL,
  create_time DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  update_time DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
  PRIMARY KEY (id),
  KEY idx_work_hour_task_date (task_id, work_date),
  KEY idx_work_hour_user_date (user_id, work_date),
  CONSTRAINT fk_work_hour_task FOREIGN KEY (task_id) REFERENCES task (id) ON DELETE CASCADE,
  CONSTRAINT fk_work_hour_user FOREIGN KEY (user_id) REFERENCES mimu_admin (id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
