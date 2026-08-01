CREATE TABLE IF NOT EXISTS production_equipment_data_point (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  equipment_id BIGINT UNSIGNED NOT NULL,
  metric_name VARCHAR(100) NOT NULL,
  metric_value TEXT NOT NULL,
  metric_unit VARCHAR(50) NOT NULL DEFAULT '',
  timestamp DATETIME(6) NOT NULL,
  quality VARCHAR(20) NOT NULL DEFAULT 'good',
  create_time DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  PRIMARY KEY (id),
  KEY idx_equipment_data_point_time (equipment_id, timestamp),
  KEY idx_equipment_data_point_metric (metric_name, timestamp),
  CONSTRAINT fk_equipment_data_point_equipment FOREIGN KEY (equipment_id) REFERENCES production_equipment (id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE IF NOT EXISTS production_equipment_alert (
  id VARCHAR(100) NOT NULL,
  equipment_id BIGINT UNSIGNED NOT NULL,
  rule_id VARCHAR(100) NOT NULL,
  name VARCHAR(100) NOT NULL,
  message TEXT NOT NULL,
  severity VARCHAR(20) NOT NULL,
  timestamp DATETIME(6) NOT NULL,
  acknowledged TINYINT(1) NOT NULL DEFAULT 0,
  acknowledged_by BIGINT UNSIGNED NULL,
  acknowledged_time DATETIME(6) NULL,
  PRIMARY KEY (id),
  KEY idx_equipment_alert_time (equipment_id, timestamp),
  KEY idx_equipment_alert_severity (severity, timestamp),
  CONSTRAINT fk_equipment_alert_equipment FOREIGN KEY (equipment_id) REFERENCES production_equipment (id) ON DELETE CASCADE,
  CONSTRAINT fk_equipment_alert_user FOREIGN KEY (acknowledged_by) REFERENCES mimu_admin (id) ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
