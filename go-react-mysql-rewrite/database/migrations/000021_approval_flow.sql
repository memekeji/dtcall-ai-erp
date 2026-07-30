CREATE TABLE IF NOT EXISTS basedata_approval_flow (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  name VARCHAR(100) NOT NULL,
  code VARCHAR(50) NOT NULL,
  description TEXT NOT NULL,
  approval_type_id BIGINT UNSIGNED NULL,
  is_active TINYINT(1) NOT NULL DEFAULT 1,
  initiator_departments VARCHAR(500) NOT NULL DEFAULT '',
  initiator_roles VARCHAR(500) NOT NULL DEFAULT '',
  initiator_users VARCHAR(500) NOT NULL DEFAULT '',
  form_fields TEXT NOT NULL,
  created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  PRIMARY KEY (id),
  UNIQUE KEY uk_approval_flow_code (code),
  KEY idx_approval_flow_type (approval_type_id),
  KEY idx_approval_flow_active (is_active),
  CONSTRAINT fk_approval_flow_type FOREIGN KEY (approval_type_id) REFERENCES basedata_approval_type (id) ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
