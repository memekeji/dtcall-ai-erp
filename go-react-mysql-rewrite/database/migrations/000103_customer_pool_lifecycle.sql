ALTER TABLE mimu_customer
  ADD COLUMN IF NOT EXISTS belong_time BIGINT UNSIGNED NOT NULL DEFAULT 0,
  ADD COLUMN IF NOT EXISTS distribute_time BIGINT UNSIGNED NOT NULL DEFAULT 0,
  ADD COLUMN IF NOT EXISTS discard_time BIGINT UNSIGNED NOT NULL DEFAULT 0;

CREATE INDEX IF NOT EXISTS idx_customer_public_pool ON mimu_customer (belong_uid, discard_time, delete_time, id);
CREATE INDEX IF NOT EXISTS idx_customer_abandoned ON mimu_customer (discard_time, delete_time, id);

CREATE TABLE IF NOT EXISTS customer_import_task (
  task_id VARCHAR(64) NOT NULL,
  status VARCHAR(20) NOT NULL DEFAULT 'queued',
  percent TINYINT UNSIGNED NOT NULL DEFAULT 0,
  message VARCHAR(500) NOT NULL DEFAULT '',
  total_rows INT UNSIGNED NOT NULL DEFAULT 0,
  success_rows INT UNSIGNED NOT NULL DEFAULT 0,
  error_rows INT UNSIGNED NOT NULL DEFAULT 0,
  errors JSON NULL,
  creator_id BIGINT UNSIGNED NOT NULL DEFAULT 0,
  create_time DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  update_time DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
  PRIMARY KEY (task_id),
  KEY idx_customer_import_creator_time (creator_id, create_time)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
