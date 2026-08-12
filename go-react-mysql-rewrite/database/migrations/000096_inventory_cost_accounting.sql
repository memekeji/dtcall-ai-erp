CREATE TABLE IF NOT EXISTS inventory_cost_adjustment (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  code VARCHAR(50) NOT NULL,
  inventory_id BIGINT UNSIGNED NOT NULL,
  before_unit_cost DECIMAL(12,4) NOT NULL,
  new_unit_cost DECIMAL(12,4) NOT NULL,
  quantity DECIMAL(12,4) NOT NULL DEFAULT 0,
  adjustment_amount DECIMAL(15,2) NOT NULL DEFAULT 0,
  status VARCHAR(20) NOT NULL DEFAULT 'pending',
  creator_id BIGINT UNSIGNED NULL,
  approver_id BIGINT UNSIGNED NULL,
  approve_time DATETIME(6) NULL,
  remark TEXT NOT NULL,
  create_time DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  update_time DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
  PRIMARY KEY (id),
  UNIQUE KEY uk_inventory_cost_adjustment_code (code),
  KEY idx_inventory_cost_adjustment_status (status),
  CONSTRAINT fk_inventory_cost_adjustment_inventory FOREIGN KEY (inventory_id) REFERENCES inventory_inventory(id),
  CONSTRAINT fk_inventory_cost_adjustment_creator FOREIGN KEY (creator_id) REFERENCES mimu_admin(id) ON DELETE SET NULL,
  CONSTRAINT fk_inventory_cost_adjustment_approver FOREIGN KEY (approver_id) REFERENCES mimu_admin(id) ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS inventory_accounting_profile (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  inventory_account_id BIGINT UNSIGNED NULL,
  purchase_clearing_account_id BIGINT UNSIGNED NULL,
  cost_of_sales_account_id BIGINT UNSIGNED NULL,
  cost_variance_account_id BIGINT UNSIGNED NULL,
  is_active TINYINT(1) NOT NULL DEFAULT 1,
  create_time DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  update_time DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
  PRIMARY KEY (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
