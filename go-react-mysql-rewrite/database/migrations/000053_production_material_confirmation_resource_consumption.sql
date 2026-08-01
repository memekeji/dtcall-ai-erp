CREATE TABLE IF NOT EXISTS production_order_material_confirmation (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  production_plan_id BIGINT UNSIGNED NOT NULL,
  material_issue_id BIGINT UNSIGNED NOT NULL,
  confirmed_quantity DECIMAL(10,4) NOT NULL,
  confirmed_by BIGINT UNSIGNED NULL,
  confirm_time DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  remarks TEXT NOT NULL,
  PRIMARY KEY (id),
  UNIQUE KEY uk_production_order_material_confirmation_plan_issue (production_plan_id, material_issue_id),
  KEY idx_production_order_material_confirmation_time (confirm_time),
  CONSTRAINT fk_production_order_material_confirmation_plan FOREIGN KEY (production_plan_id) REFERENCES production_plan(id) ON DELETE CASCADE,
  CONSTRAINT fk_production_order_material_confirmation_issue FOREIGN KEY (material_issue_id) REFERENCES production_material_issue(id) ON DELETE CASCADE,
  CONSTRAINT fk_production_order_material_confirmation_user FOREIGN KEY (confirmed_by) REFERENCES mimu_admin(id) ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS production_resource_consumption (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  production_task_id BIGINT UNSIGNED NOT NULL,
  resource_type VARCHAR(50) NOT NULL,
  resource_name VARCHAR(100) NOT NULL,
  consumed_quantity DECIMAL(10,4) NOT NULL,
  unit VARCHAR(20) NOT NULL,
  cost DECIMAL(12,2) NOT NULL DEFAULT 0,
  consumption_time DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  created_by BIGINT UNSIGNED NULL,
  PRIMARY KEY (id),
  KEY idx_production_resource_consumption_task_time (production_task_id, consumption_time),
  CONSTRAINT fk_production_resource_consumption_task FOREIGN KEY (production_task_id) REFERENCES production_task(id) ON DELETE CASCADE,
  CONSTRAINT fk_production_resource_consumption_user FOREIGN KEY (created_by) REFERENCES mimu_admin(id) ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
