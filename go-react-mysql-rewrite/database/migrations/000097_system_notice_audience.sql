CREATE TABLE IF NOT EXISTS system_notice_target_department (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  notice_id BIGINT UNSIGNED NOT NULL,
  department_id BIGINT UNSIGNED NOT NULL,
  PRIMARY KEY (id),
  UNIQUE KEY uk_system_notice_target_department (notice_id, department_id),
  KEY idx_system_notice_target_department_department (department_id),
  CONSTRAINT fk_system_notice_target_department_notice FOREIGN KEY (notice_id) REFERENCES system_notice(id) ON DELETE CASCADE,
  CONSTRAINT fk_system_notice_target_department_department FOREIGN KEY (department_id) REFERENCES department_department(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE IF NOT EXISTS system_notice_target_user (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  notice_id BIGINT UNSIGNED NOT NULL,
  user_id BIGINT UNSIGNED NOT NULL,
  PRIMARY KEY (id),
  UNIQUE KEY uk_system_notice_target_user (notice_id, user_id),
  KEY idx_system_notice_target_user_user (user_id),
  CONSTRAINT fk_system_notice_target_user_notice FOREIGN KEY (notice_id) REFERENCES system_notice(id) ON DELETE CASCADE,
  CONSTRAINT fk_system_notice_target_user_user FOREIGN KEY (user_id) REFERENCES mimu_admin(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
