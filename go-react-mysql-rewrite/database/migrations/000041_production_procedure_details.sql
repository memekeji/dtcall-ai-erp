ALTER TABLE production_procedure
  ADD COLUMN description TEXT NOT NULL,
  ADD COLUMN standard_time DECIMAL(8,2) NOT NULL DEFAULT 0,
  ADD COLUMN cost_per_hour DECIMAL(10,2) NOT NULL DEFAULT 0,
  ADD COLUMN department_id BIGINT UNSIGNED NULL,
  ADD COLUMN sort INT NOT NULL DEFAULT 0,
  ADD COLUMN create_time DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  ADD COLUMN update_time DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
  ADD KEY idx_production_procedure_department (department_id),
  ADD CONSTRAINT fk_production_procedure_department FOREIGN KEY (department_id) REFERENCES mimu_department (id) ON DELETE SET NULL;
