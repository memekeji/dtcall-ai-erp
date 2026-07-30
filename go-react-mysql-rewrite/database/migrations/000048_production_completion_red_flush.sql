CREATE TABLE IF NOT EXISTS production_work_completion_red_flush (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  code VARCHAR(50) NOT NULL,
  completion_report_id BIGINT UNSIGNED NOT NULL,
  red_flush_date DATE NOT NULL,
  red_flush_reason TEXT NOT NULL,
  red_flush_quantity DECIMAL(10,2) NOT NULL,
  status TINYINT UNSIGNED NOT NULL DEFAULT 1,
  create_time DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  approved_time DATETIME(6) NULL,
  executed_time DATETIME(6) NULL,
  PRIMARY KEY (id),
  UNIQUE KEY uk_completion_red_flush_code (code),
  KEY idx_completion_red_flush_report (completion_report_id),
  CONSTRAINT fk_completion_red_flush_report FOREIGN KEY (completion_report_id) REFERENCES production_work_completion_report(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
