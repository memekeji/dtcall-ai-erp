CREATE TABLE IF NOT EXISTS ai_workflow_variable (
 id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
 workflow_id CHAR(36) NOT NULL,
 name VARCHAR(100) NOT NULL,
 data_type VARCHAR(20) NOT NULL DEFAULT 'string',
 default_value JSON NULL,
 description TEXT NOT NULL,
 is_required BOOLEAN NOT NULL DEFAULT FALSE,
 created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
 updated_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
 PRIMARY KEY(id),
 KEY idx_ai_workflow_variable_workflow(workflow_id),
 UNIQUE KEY uq_ai_workflow_variable_name(workflow_id,name)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
