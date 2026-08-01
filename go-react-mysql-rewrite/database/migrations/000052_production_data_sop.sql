CREATE TABLE IF NOT EXISTS production_data_collection (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  task_id BIGINT UNSIGNED NOT NULL,
  equipment_id BIGINT UNSIGNED NOT NULL,
  parameter_name VARCHAR(50) NOT NULL,
  parameter_value DECIMAL(10,4) NOT NULL,
  unit VARCHAR(20) NOT NULL,
  standard_min DECIMAL(10,4) NULL,
  standard_max DECIMAL(10,4) NULL,
  is_normal TINYINT(1) NOT NULL DEFAULT 1,
  collect_time DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  create_time DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  PRIMARY KEY (id), KEY idx_production_data_collection_time (collect_time), KEY idx_production_data_collection_task (task_id), KEY idx_production_data_collection_equipment (equipment_id),
  CONSTRAINT fk_production_data_collection_task FOREIGN KEY (task_id) REFERENCES production_task(id) ON DELETE CASCADE,
  CONSTRAINT fk_production_data_collection_equipment FOREIGN KEY (equipment_id) REFERENCES production_equipment(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
CREATE TABLE IF NOT EXISTS production_sop (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  name VARCHAR(100) NOT NULL, code VARCHAR(50) NOT NULL, procedure_id BIGINT UNSIGNED NOT NULL, version VARCHAR(20) NOT NULL DEFAULT '1.0', content TEXT NOT NULL,
  safety_requirements TEXT NOT NULL, quality_standards TEXT NOT NULL, tools_required TEXT NOT NULL, file_path VARCHAR(500) NOT NULL, status TINYINT(1) NOT NULL DEFAULT 1,
  create_time DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6), update_time DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
  PRIMARY KEY (id), UNIQUE KEY uk_production_sop_code (code), KEY idx_production_sop_procedure (procedure_id),
  CONSTRAINT fk_production_sop_procedure FOREIGN KEY (procedure_id) REFERENCES production_procedure(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
