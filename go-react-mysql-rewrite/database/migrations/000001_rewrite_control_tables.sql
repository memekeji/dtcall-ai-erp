CREATE TABLE IF NOT EXISTS rewrite_module_migration_status (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  module_key VARCHAR(80) NOT NULL,
  legacy_path VARCHAR(255) NOT NULL,
  migrate_rank INT NOT NULL,
  schema_status ENUM('pending', 'mapped', 'migrated', 'verified') NOT NULL DEFAULT 'pending',
  data_status ENUM('pending', 'imported', 'verified') NOT NULL DEFAULT 'pending',
  api_status ENUM('pending', 'implemented', 'verified') NOT NULL DEFAULT 'pending',
  frontend_status ENUM('pending', 'implemented', 'verified') NOT NULL DEFAULT 'pending',
  permission_status ENUM('pending', 'implemented', 'verified') NOT NULL DEFAULT 'pending',
  regression_status ENUM('pending', 'running', 'passed', 'failed') NOT NULL DEFAULT 'pending',
  notes TEXT NULL,
  created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  updated_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
  PRIMARY KEY (id),
  UNIQUE KEY uniq_rewrite_module_key (module_key),
  KEY idx_rewrite_module_rank (migrate_rank),
  KEY idx_rewrite_module_regression (regression_status)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE IF NOT EXISTS rewrite_parity_check_result (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  module_key VARCHAR(80) NOT NULL,
  check_type ENUM('route', 'schema', 'data', 'api', 'frontend', 'permission', 'file', 'workflow', 'ai', 'regression') NOT NULL,
  legacy_reference VARCHAR(500) NOT NULL,
  rewrite_reference VARCHAR(500) NULL,
  status ENUM('pending', 'passed', 'failed', 'waived') NOT NULL DEFAULT 'pending',
  evidence_path VARCHAR(500) NULL,
  notes TEXT NULL,
  checked_at DATETIME(6) NULL,
  created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  updated_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
  PRIMARY KEY (id),
  KEY idx_rewrite_parity_module (module_key),
  KEY idx_rewrite_parity_type_status (check_type, status)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

