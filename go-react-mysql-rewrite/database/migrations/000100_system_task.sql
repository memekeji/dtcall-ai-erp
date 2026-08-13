CREATE TABLE IF NOT EXISTS system_task (
  id BIGINT NOT NULL AUTO_INCREMENT PRIMARY KEY,
  name VARCHAR(200) NOT NULL,
  command TEXT NOT NULL,
  cron_expression VARCHAR(100) NOT NULL,
  description TEXT NOT NULL,
  status VARCHAR(20) NOT NULL DEFAULT 'inactive',
  last_run_time DATETIME NULL,
  next_run_time DATETIME NULL,
  run_count INT NOT NULL DEFAULT 0,
  error_count INT NOT NULL DEFAULT 0,
  last_error TEXT NOT NULL,
  creator_id BIGINT NULL,
  created_at DATETIME NOT NULL,
  updated_at DATETIME NOT NULL,
  KEY idx_system_task_status_created (status, created_at)
);

CREATE TABLE IF NOT EXISTS system_task_run (
  id BIGINT NOT NULL AUTO_INCREMENT PRIMARY KEY,
  task_id BIGINT NOT NULL,
  status VARCHAR(20) NOT NULL DEFAULT 'queued',
  trigger_type VARCHAR(20) NOT NULL,
  message TEXT NOT NULL,
  started_at DATETIME NOT NULL,
  finished_at DATETIME NULL,
  created_at DATETIME NOT NULL,
  KEY idx_system_task_run_task_started (task_id, started_at)
);
