CREATE TABLE IF NOT EXISTS project_risk_analysis (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  project_id BIGINT UNSIGNED NOT NULL,
  risk_level VARCHAR(20) NOT NULL DEFAULT 'unknown', risk_score TINYINT UNSIGNED NOT NULL DEFAULT 0, warning_count SMALLINT UNSIGNED NOT NULL DEFAULT 0,
  summary TEXT NOT NULL, key_risks JSON NOT NULL, suggestions JSON NOT NULL, recommended_action VARCHAR(50) NOT NULL, confidence DECIMAL(5,4) NOT NULL DEFAULT 0,
  metrics JSON NOT NULL, analysis_payload JSON NOT NULL, trigger_source VARCHAR(20) NOT NULL, triggered_by BIGINT UNSIGNED NULL,
  analyzed_at DATETIME(6) NOT NULL, create_time DATETIME(6) NOT NULL, update_time DATETIME(6) NOT NULL,
  PRIMARY KEY (id), KEY idx_project_risk_project_time (project_id,analyzed_at), KEY idx_project_risk_level_time (risk_level,analyzed_at),
  CONSTRAINT fk_project_risk_project FOREIGN KEY(project_id) REFERENCES project(id) ON DELETE CASCADE,
  CONSTRAINT fk_project_risk_actor FOREIGN KEY(triggered_by) REFERENCES mimu_admin(id) ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
