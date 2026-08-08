CREATE TABLE IF NOT EXISTS ai_operation_confirmation (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  session_id VARCHAR(100) NOT NULL DEFAULT '',
  intent VARCHAR(64) NOT NULL,
  action VARCHAR(100) NOT NULL,
  payload JSON NOT NULL,
  status VARCHAR(20) NOT NULL DEFAULT 'pending',
  user_id BIGINT UNSIGNED NULL,
  confirmed_by BIGINT UNSIGNED NULL,
  created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  updated_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
  PRIMARY KEY (id),
  KEY idx_ai_operation_user_status (user_id, status, created_at),
  CONSTRAINT fk_ai_operation_user FOREIGN KEY (user_id) REFERENCES mimu_admin(id) ON DELETE SET NULL,
  CONSTRAINT fk_ai_operation_confirmer FOREIGN KEY (confirmed_by) REFERENCES mimu_admin(id) ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
