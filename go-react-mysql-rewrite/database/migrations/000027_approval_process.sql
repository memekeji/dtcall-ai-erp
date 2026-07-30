CREATE TABLE IF NOT EXISTS basedata_approval_step (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  flow_id BIGINT UNSIGNED NOT NULL,
  step_name VARCHAR(100) NOT NULL,
  step_order INT NOT NULL,
  step_type VARCHAR(20) NOT NULL DEFAULT 'specific_user',
  action_type VARCHAR(20) NOT NULL DEFAULT 'approve',
  approver_id BIGINT UNSIGNED NULL,
  approval_mode VARCHAR(20) NOT NULL DEFAULT 'single',
  require_comment TINYINT(1) NOT NULL DEFAULT 0,
  comment_hint VARCHAR(200) NOT NULL DEFAULT '请输入审批意见',
  created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  PRIMARY KEY (id),
  UNIQUE KEY uk_approval_step_flow_order (flow_id, step_order),
  KEY idx_approval_step_approver (approver_id),
  CONSTRAINT fk_approval_step_flow FOREIGN KEY (flow_id) REFERENCES basedata_approval_flow (id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE IF NOT EXISTS basedata_approval_task (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  approval_id BIGINT UNSIGNED NOT NULL,
  step_id BIGINT UNSIGNED NOT NULL,
  handler_id BIGINT UNSIGNED NULL,
  status VARCHAR(20) NOT NULL DEFAULT 'pending',
  result VARCHAR(50) NOT NULL DEFAULT '',
  comment TEXT NOT NULL,
  created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  updated_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
  completed_at DATETIME(6) NULL,
  PRIMARY KEY (id),
  KEY idx_approval_task_handler_pending (handler_id, status, created_at),
  KEY idx_approval_task_approval (approval_id, status),
  KEY idx_approval_task_step (step_id),
  CONSTRAINT fk_approval_task_request FOREIGN KEY (approval_id) REFERENCES oa_approval_request (id) ON DELETE CASCADE,
  CONSTRAINT fk_approval_task_step FOREIGN KEY (step_id) REFERENCES basedata_approval_step (id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE IF NOT EXISTS mimu_approval_record (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  approval_id BIGINT UNSIGNED NOT NULL,
  step_id BIGINT UNSIGNED NULL,
  step_order INT NOT NULL DEFAULT 0,
  step_name VARCHAR(100) NOT NULL,
  action VARCHAR(20) NOT NULL,
  comment TEXT NOT NULL,
  handler_id BIGINT UNSIGNED NULL,
  created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  PRIMARY KEY (id),
  KEY idx_approval_record_approval_created (approval_id, created_at, id),
  KEY idx_approval_record_handler (handler_id),
  CONSTRAINT fk_approval_record_request FOREIGN KEY (approval_id) REFERENCES oa_approval_request (id) ON DELETE CASCADE,
  CONSTRAINT fk_approval_record_step FOREIGN KEY (step_id) REFERENCES basedata_approval_step (id) ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

INSERT INTO basedata_approval_task (approval_id, step_id, handler_id, status, created_at, updated_at)
SELECT r.id, s.id, s.approver_id, 'pending', NOW(6), NOW(6)
FROM oa_approval_request r
INNER JOIN basedata_approval_step s ON s.flow_id = r.flow_id
LEFT JOIN basedata_approval_step prior ON prior.flow_id = s.flow_id AND prior.step_order < s.step_order
LEFT JOIN basedata_approval_task task ON task.approval_id = r.id
WHERE r.status IN ('pending', 'in_review') AND prior.id IS NULL AND task.id IS NULL;
