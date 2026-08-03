CREATE TABLE IF NOT EXISTS spider_acquisition_task (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT, name VARCHAR(200) NOT NULL, target_description TEXT NOT NULL, target_count INT UNSIGNED NOT NULL DEFAULT 100,
  target_spec JSON NOT NULL, source_config JSON NOT NULL, created_by_id BIGINT UNSIGNED NULL, status VARCHAR(20) NOT NULL DEFAULT 'draft', priority SMALLINT UNSIGNED NOT NULL DEFAULT 100, next_run_at DATETIME(6) NULL,
  created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6), updated_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6), PRIMARY KEY(id), KEY idx_spider_task_status_next(status,next_run_at),
  CONSTRAINT chk_spider_task_status CHECK(status IN ('draft','queued','planning','running','enriching','qualifying','completed','partial','failed','cancelled')),
  CONSTRAINT fk_spider_task_creator FOREIGN KEY(created_by_id) REFERENCES mimu_admin(id) ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
CREATE TABLE IF NOT EXISTS spider_acquisition_run (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT, task_id BIGINT UNSIGNED NOT NULL, status VARCHAR(20) NOT NULL DEFAULT 'pending', attempt INT UNSIGNED NOT NULL DEFAULT 1, cancel_requested_at DATETIME(6) NULL, created_by_id BIGINT UNSIGNED NULL,
  created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6), PRIMARY KEY(id), KEY idx_spider_run_task(task_id,created_at),
  CONSTRAINT fk_spider_run_task FOREIGN KEY(task_id) REFERENCES spider_acquisition_task(id) ON DELETE CASCADE,
  CONSTRAINT fk_spider_run_creator FOREIGN KEY(created_by_id) REFERENCES mimu_admin(id) ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
