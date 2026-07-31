CREATE TABLE IF NOT EXISTS production_procedure_set (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  name VARCHAR(100) NOT NULL,
  code VARCHAR(50) NOT NULL,
  description TEXT NOT NULL,
  total_time DECIMAL(10,2) NOT NULL DEFAULT 0,
  total_cost DECIMAL(12,2) NOT NULL DEFAULT 0,
  status TINYINT(1) NOT NULL DEFAULT 1,
  create_time DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  update_time DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
  PRIMARY KEY (id), UNIQUE KEY uk_production_procedure_set_code (code)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
CREATE TABLE IF NOT EXISTS production_procedure_set_item (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT, procedure_set_id BIGINT UNSIGNED NOT NULL,
  procedure_id BIGINT UNSIGNED NOT NULL, sequence INT NOT NULL, estimated_time DECIMAL(8,2) NOT NULL DEFAULT 0,
  PRIMARY KEY (id), UNIQUE KEY uk_procedure_set_procedure (procedure_set_id,procedure_id),
  KEY idx_procedure_set_sequence (procedure_set_id,sequence),
  CONSTRAINT fk_procedure_set_item_set FOREIGN KEY (procedure_set_id) REFERENCES production_procedure_set(id) ON DELETE CASCADE,
  CONSTRAINT fk_procedure_set_item_procedure FOREIGN KEY (procedure_id) REFERENCES production_procedure(id) ON DELETE RESTRICT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
CREATE TABLE IF NOT EXISTS production_process_route (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT, name VARCHAR(100) NOT NULL, code VARCHAR(50) NOT NULL,
  description TEXT NOT NULL, product_id BIGINT UNSIGNED NULL, total_time DECIMAL(10,2) NOT NULL DEFAULT 0,
  total_cost DECIMAL(12,2) NOT NULL DEFAULT 0, status TINYINT UNSIGNED NOT NULL DEFAULT 1,
  version VARCHAR(20) NOT NULL DEFAULT '1.0', effective_date DATE NULL, expiry_date DATE NULL,
  create_time DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6), update_time DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
  PRIMARY KEY (id), UNIQUE KEY uk_production_process_route_code (code), KEY idx_production_process_route_status (status)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
CREATE TABLE IF NOT EXISTS production_process_route_item (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT, process_route_id BIGINT UNSIGNED NOT NULL, procedure_id BIGINT UNSIGNED NOT NULL,
  sequence INT NOT NULL, estimated_time DECIMAL(8,2) NOT NULL DEFAULT 0, workstation VARCHAR(100) NOT NULL DEFAULT '',
  work_instruction TEXT NOT NULL, quality_check_points TEXT NOT NULL, cycle_time DECIMAL(8,2) NOT NULL DEFAULT 0,
  PRIMARY KEY (id), UNIQUE KEY uk_process_route_procedure (process_route_id,procedure_id), KEY idx_process_route_sequence (process_route_id,sequence),
  CONSTRAINT fk_process_route_item_route FOREIGN KEY (process_route_id) REFERENCES production_process_route(id) ON DELETE CASCADE,
  CONSTRAINT fk_process_route_item_procedure FOREIGN KEY (procedure_id) REFERENCES production_procedure(id) ON DELETE RESTRICT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
