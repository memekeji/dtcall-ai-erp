CREATE TABLE IF NOT EXISTS production_procedure (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  name VARCHAR(100) NOT NULL,
  code VARCHAR(50) NOT NULL,
  status TINYINT(1) NOT NULL DEFAULT 1,
  PRIMARY KEY (id),
  UNIQUE KEY uk_production_procedure_code (code)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE IF NOT EXISTS production_equipment (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  name VARCHAR(100) NOT NULL,
  code VARCHAR(50) NOT NULL,
  status TINYINT UNSIGNED NOT NULL DEFAULT 1,
  PRIMARY KEY (id),
  UNIQUE KEY uk_production_equipment_code (code)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE IF NOT EXISTS production_plan (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  name VARCHAR(100) NOT NULL,
  code VARCHAR(50) NOT NULL,
  status TINYINT UNSIGNED NOT NULL DEFAULT 1,
  create_time DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  PRIMARY KEY (id),
  UNIQUE KEY uk_production_plan_code (code)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE IF NOT EXISTS production_task (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  plan_id BIGINT UNSIGNED NOT NULL,
  name VARCHAR(100) NOT NULL,
  code VARCHAR(50) NOT NULL,
  procedure_id BIGINT UNSIGNED NOT NULL,
  equipment_id BIGINT UNSIGNED NULL,
  quantity DECIMAL(10,2) NOT NULL,
  completed_quantity DECIMAL(10,2) NOT NULL DEFAULT 0,
  qualified_quantity DECIMAL(10,2) NOT NULL DEFAULT 0,
  defective_quantity DECIMAL(10,2) NOT NULL DEFAULT 0,
  plan_start_time DATETIME(6) NOT NULL,
  plan_end_time DATETIME(6) NOT NULL,
  actual_start_time DATETIME(6) NULL,
  actual_end_time DATETIME(6) NULL,
  status TINYINT UNSIGNED NOT NULL DEFAULT 1,
  assignee_id BIGINT UNSIGNED NULL,
  description TEXT NOT NULL,
  creator_id BIGINT UNSIGNED NOT NULL,
  suspended_by BIGINT UNSIGNED NULL,
  suspended_time DATETIME(6) NULL,
  suspend_reason TEXT NOT NULL,
  create_time DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  update_time DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
  PRIMARY KEY (id),
  UNIQUE KEY uk_production_task_code (code),
  KEY idx_production_task_status_time (status, plan_start_time),
  KEY idx_production_task_plan (plan_id, status),
  KEY idx_production_task_assignee (assignee_id, status),
  KEY idx_production_task_equipment (equipment_id, status),
  CONSTRAINT fk_production_task_plan FOREIGN KEY (plan_id) REFERENCES production_plan (id) ON DELETE CASCADE,
  CONSTRAINT fk_production_task_procedure FOREIGN KEY (procedure_id) REFERENCES production_procedure (id) ON DELETE RESTRICT,
  CONSTRAINT fk_production_task_equipment FOREIGN KEY (equipment_id) REFERENCES production_equipment (id) ON DELETE SET NULL,
  CONSTRAINT fk_production_task_assignee FOREIGN KEY (assignee_id) REFERENCES mimu_admin (id) ON DELETE SET NULL,
  CONSTRAINT fk_production_task_creator FOREIGN KEY (creator_id) REFERENCES mimu_admin (id) ON DELETE RESTRICT,
  CONSTRAINT fk_production_task_suspended_by FOREIGN KEY (suspended_by) REFERENCES mimu_admin (id) ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
