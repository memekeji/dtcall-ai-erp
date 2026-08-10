CREATE TABLE IF NOT EXISTS ai_workflow_audit_log (
 id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
 user_id BIGINT UNSIGNED NULL,
 operation_type VARCHAR(50) NOT NULL,
 resource_type VARCHAR(50) NOT NULL,
 resource_id VARCHAR(100) NOT NULL,
 details JSON NOT NULL,
 ip_address VARCHAR(45) NULL,
 created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
 PRIMARY KEY(id),
 KEY idx_ai_workflow_audit_user(user_id,created_at),
 KEY idx_ai_workflow_audit_resource(resource_type,resource_id,created_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
