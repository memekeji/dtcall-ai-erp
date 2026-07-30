CREATE TABLE IF NOT EXISTS basedata_region (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  name VARCHAR(100) NOT NULL,
  code VARCHAR(20) NOT NULL,
  parent_id BIGINT UNSIGNED NULL,
  level INT NOT NULL DEFAULT 1,
  sort_order INT NOT NULL DEFAULT 0,
  is_active TINYINT(1) NOT NULL DEFAULT 1,
  created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  PRIMARY KEY (id),
  UNIQUE KEY uniq_basedata_region_code (code),
  KEY idx_basedata_region_parent (parent_id),
  KEY idx_basedata_region_order (sort_order, code),
  CONSTRAINT fk_basedata_region_parent
    FOREIGN KEY (parent_id) REFERENCES basedata_region (id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE IF NOT EXISTS basedata_enterprise (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  name VARCHAR(200) NOT NULL,
  code VARCHAR(50) NOT NULL,
  legal_name VARCHAR(200) NOT NULL,
  tax_number VARCHAR(50) NOT NULL,
  legal_person VARCHAR(50) NOT NULL,
  registered_capital DECIMAL(15,2) NULL,
  business_scope TEXT NOT NULL,
  address VARCHAR(500) NOT NULL,
  contact_phone VARCHAR(50) NOT NULL,
  contact_email VARCHAR(254) NOT NULL,
  website VARCHAR(200) NOT NULL,
  logo VARCHAR(100) NOT NULL,
  is_active TINYINT(1) NOT NULL DEFAULT 1,
  created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  PRIMARY KEY (id),
  UNIQUE KEY uniq_basedata_enterprise_code (code),
  UNIQUE KEY uniq_basedata_enterprise_tax_number (tax_number),
  KEY idx_basedata_enterprise_active (is_active)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
