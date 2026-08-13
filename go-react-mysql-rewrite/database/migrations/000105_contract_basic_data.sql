CREATE TABLE IF NOT EXISTS basedata_contract_category (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT, name VARCHAR(100) NOT NULL, code VARCHAR(50) NOT NULL,
  parent_id BIGINT UNSIGNED NULL, description TEXT NOT NULL, template_path VARCHAR(200) NOT NULL DEFAULT '',
  sort_order INT NOT NULL DEFAULT 0, is_active TINYINT(1) NOT NULL DEFAULT 1, created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  PRIMARY KEY (id), UNIQUE KEY uk_contract_basic_category_code (code), KEY idx_contract_basic_category_parent (parent_id,is_active,sort_order)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE IF NOT EXISTS basedata_product_category (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT, name VARCHAR(100) NOT NULL, code VARCHAR(50) NOT NULL,
  parent_id BIGINT UNSIGNED NULL, description TEXT NOT NULL, template_path VARCHAR(200) NOT NULL DEFAULT '',
  sort_order INT NOT NULL DEFAULT 0, is_active TINYINT(1) NOT NULL DEFAULT 1, created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  PRIMARY KEY (id), UNIQUE KEY uk_contract_product_category_code (code), KEY idx_contract_product_category_parent (parent_id,is_active,sort_order)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE IF NOT EXISTS basedata_service_category (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT, name VARCHAR(100) NOT NULL, code VARCHAR(50) NOT NULL,
  parent_id BIGINT UNSIGNED NULL, description TEXT NOT NULL, template_path VARCHAR(200) NOT NULL DEFAULT '',
  sort_order INT NOT NULL DEFAULT 0, is_active TINYINT(1) NOT NULL DEFAULT 1, created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  PRIMARY KEY (id), UNIQUE KEY uk_contract_service_category_code (code), KEY idx_contract_service_category_parent (parent_id,is_active,sort_order)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE IF NOT EXISTS basedata_purchase_category (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT, name VARCHAR(100) NOT NULL, code VARCHAR(50) NOT NULL,
  parent_id BIGINT UNSIGNED NULL, description TEXT NOT NULL, template_path VARCHAR(200) NOT NULL DEFAULT '',
  sort_order INT NOT NULL DEFAULT 0, is_active TINYINT(1) NOT NULL DEFAULT 1, created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  PRIMARY KEY (id), UNIQUE KEY uk_contract_purchase_category_code (code), KEY idx_contract_purchase_category_parent (parent_id,is_active,sort_order)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE IF NOT EXISTS basedata_purchase_item (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT, name VARCHAR(200) NOT NULL, code VARCHAR(50) NOT NULL,
  category_id BIGINT UNSIGNED NOT NULL, specification VARCHAR(500) NOT NULL DEFAULT '', unit VARCHAR(20) NOT NULL DEFAULT '',
  reference_price DECIMAL(12,2) NULL, supplier_id BIGINT UNSIGNED NULL, description TEXT NOT NULL, is_active TINYINT(1) NOT NULL DEFAULT 1,
  created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6), PRIMARY KEY (id), UNIQUE KEY uk_contract_purchase_item_code (code),
  KEY idx_contract_purchase_item_category (category_id,is_active), KEY idx_contract_purchase_item_supplier (supplier_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE IF NOT EXISTS contract_product (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT, name VARCHAR(100) NOT NULL, code VARCHAR(50) NOT NULL,
  cate_id BIGINT UNSIGNED NULL, specs VARCHAR(100) NOT NULL DEFAULT '', unit VARCHAR(20) NOT NULL DEFAULT '', price DECIMAL(10,2) NOT NULL DEFAULT 0,
  remark TEXT NOT NULL, admin_id BIGINT UNSIGNED NULL, create_time DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  update_time DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6), delete_time DATETIME(6) NULL,
  PRIMARY KEY (id), UNIQUE KEY uk_contract_product_code (code), KEY idx_contract_product_active (delete_time,cate_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE IF NOT EXISTS contract_services (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT, title VARCHAR(100) NOT NULL, code VARCHAR(50) NOT NULL,
  unit VARCHAR(20) NOT NULL DEFAULT '', price DECIMAL(10,2) NOT NULL DEFAULT 0, remark TEXT NOT NULL, admin_id BIGINT UNSIGNED NULL,
  create_time DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6), update_time DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6), delete_time DATETIME(6) NULL,
  PRIMARY KEY (id), UNIQUE KEY uk_contract_services_code (code), KEY idx_contract_services_active (delete_time)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
