ALTER TABLE production_equipment
  ADD COLUMN IF NOT EXISTS department_id BIGINT UNSIGNED NULL,
  ADD KEY idx_production_equipment_department (department_id),
  ADD CONSTRAINT fk_production_equipment_department FOREIGN KEY (department_id) REFERENCES department_department(id) ON DELETE SET NULL;
