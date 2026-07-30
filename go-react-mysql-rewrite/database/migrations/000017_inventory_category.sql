CREATE TABLE IF NOT EXISTS inventory_category (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  name VARCHAR(100) NOT NULL,
  code VARCHAR(50) NOT NULL,
  category_type VARCHAR(20) NOT NULL DEFAULT 'material',
  parent_id BIGINT UNSIGNED NULL,
  description TEXT NOT NULL,
  status TINYINT NOT NULL DEFAULT 1,
  sort INT NOT NULL DEFAULT 0,
  create_time DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  update_time DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
  PRIMARY KEY (id),
  UNIQUE KEY uk_inventory_category_code (code),
  KEY idx_inventory_category_parent_sort (parent_id, sort, code),
  CONSTRAINT fk_inventory_category_parent FOREIGN KEY (parent_id) REFERENCES inventory_category (id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
