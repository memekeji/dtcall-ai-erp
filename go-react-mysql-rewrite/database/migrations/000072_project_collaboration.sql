CREATE TABLE IF NOT EXISTS project_step (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  project_id BIGINT UNSIGNED NOT NULL,
  name VARCHAR(255) NOT NULL,
  description TEXT NOT NULL,
  manager_id BIGINT UNSIGNED NULL,
  start_date DATE NULL,
  end_date DATE NULL,
  sort SMALLINT NOT NULL DEFAULT 0,
  is_current TINYINT(1) NOT NULL DEFAULT 0,
  progress TINYINT UNSIGNED NOT NULL DEFAULT 0,
  create_time DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  update_time DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
  PRIMARY KEY (id),
  KEY idx_project_step_project_sort (project_id, sort, id),
  KEY idx_project_step_manager (manager_id),
  CONSTRAINT fk_project_step_project FOREIGN KEY (project_id) REFERENCES project(id) ON DELETE CASCADE,
  CONSTRAINT fk_project_step_manager FOREIGN KEY (manager_id) REFERENCES mimu_admin(id) ON DELETE SET NULL,
  CONSTRAINT chk_project_step_progress CHECK (progress <= 100)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS project_document (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  project_id BIGINT UNSIGNED NOT NULL,
  title VARCHAR(255) NOT NULL,
  content LONGTEXT NOT NULL,
  file_path VARCHAR(500) NOT NULL DEFAULT '',
  creator_id BIGINT UNSIGNED NULL,
  create_time DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  update_time DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
  delete_time DATETIME(6) NULL,
  PRIMARY KEY (id),
  KEY idx_project_document_active (project_id, delete_time, create_time),
  CONSTRAINT fk_project_document_project FOREIGN KEY (project_id) REFERENCES project(id) ON DELETE CASCADE,
  CONSTRAINT fk_project_document_creator FOREIGN KEY (creator_id) REFERENCES mimu_admin(id) ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
