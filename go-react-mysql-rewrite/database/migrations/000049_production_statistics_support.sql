ALTER TABLE production_plan
  ADD COLUMN department_id BIGINT UNSIGNED NULL,
  ADD KEY idx_production_plan_department_date (department_id, plan_start_date),
  ADD CONSTRAINT fk_production_plan_department FOREIGN KEY (department_id) REFERENCES department_department (id) ON DELETE SET NULL;

CREATE TABLE IF NOT EXISTS production_resource_consumption (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  production_task_id BIGINT UNSIGNED NOT NULL,
  resource_type VARCHAR(50) NOT NULL,
  resource_name VARCHAR(100) NOT NULL,
  consumed_quantity DECIMAL(10,4) NOT NULL,
  unit VARCHAR(20) NOT NULL,
  cost DECIMAL(12,2) NOT NULL DEFAULT 0,
  consumption_time DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  created_by_id BIGINT UNSIGNED NULL,
  PRIMARY KEY (id),
  KEY idx_production_resource_consumption_time (consumption_time),
  KEY idx_production_resource_consumption_task (production_task_id),
  CONSTRAINT fk_production_resource_consumption_task FOREIGN KEY (production_task_id) REFERENCES production_task(id) ON DELETE CASCADE,
  CONSTRAINT fk_production_resource_consumption_creator FOREIGN KEY (created_by_id) REFERENCES mimu_admin(id) ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
