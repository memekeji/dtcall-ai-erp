CREATE TABLE IF NOT EXISTS basedata_project_category (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  name VARCHAR(100) NOT NULL,
  code VARCHAR(50) NOT NULL,
  description TEXT NOT NULL,
  color VARCHAR(20) NOT NULL DEFAULT '',
  sort_order INT NOT NULL DEFAULT 0,
  is_active TINYINT(1) NOT NULL DEFAULT 1,
  created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  PRIMARY KEY (id),
  UNIQUE KEY uk_project_category_code (code),
  KEY idx_project_category_active_sort (is_active, sort_order, name)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE IF NOT EXISTS project (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  name VARCHAR(255) NOT NULL,
  code VARCHAR(100) NOT NULL,
  description TEXT NOT NULL,
  category_id BIGINT UNSIGNED NULL,
  customer_id BIGINT UNSIGNED NOT NULL,
  manager_id BIGINT UNSIGNED NULL,
  department_id BIGINT UNSIGNED NULL,
  start_date DATE NOT NULL,
  end_date DATE NOT NULL,
  budget DECIMAL(15,2) NOT NULL DEFAULT 0,
  actual_cost DECIMAL(15,2) NOT NULL DEFAULT 0,
  status TINYINT UNSIGNED NOT NULL DEFAULT 1,
  priority TINYINT UNSIGNED NOT NULL DEFAULT 2,
  progress TINYINT UNSIGNED NOT NULL DEFAULT 0,
  creator_id BIGINT UNSIGNED NOT NULL,
  create_time DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  update_time DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
  delete_time DATETIME(6) NULL,
  PRIMARY KEY (id),
  UNIQUE KEY uk_project_code (code),
  KEY idx_project_scope (creator_id, manager_id, delete_time, create_time),
  KEY idx_project_customer_active (customer_id, delete_time),
  KEY idx_project_category_status (category_id, status, delete_time),
  KEY idx_project_date (end_date, status),
  CONSTRAINT fk_project_category FOREIGN KEY (category_id) REFERENCES basedata_project_category (id) ON DELETE SET NULL,
  CONSTRAINT fk_project_customer FOREIGN KEY (customer_id) REFERENCES mimu_customer (id) ON DELETE RESTRICT,
  CONSTRAINT fk_project_manager FOREIGN KEY (manager_id) REFERENCES mimu_admin (id) ON DELETE SET NULL,
  CONSTRAINT fk_project_creator FOREIGN KEY (creator_id) REFERENCES mimu_admin (id) ON DELETE RESTRICT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE IF NOT EXISTS project_member (
  project_id BIGINT UNSIGNED NOT NULL,
  user_id BIGINT UNSIGNED NOT NULL,
  PRIMARY KEY (project_id, user_id),
  KEY idx_project_member_user (user_id, project_id),
  CONSTRAINT fk_project_member_project FOREIGN KEY (project_id) REFERENCES project (id) ON DELETE CASCADE,
  CONSTRAINT fk_project_member_user FOREIGN KEY (user_id) REFERENCES mimu_admin (id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
