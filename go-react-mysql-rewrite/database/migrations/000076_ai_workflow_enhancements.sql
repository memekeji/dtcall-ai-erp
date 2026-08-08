CREATE TABLE IF NOT EXISTS ai_workflow_permission (
 id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
 workflow_id CHAR(36) NOT NULL,
 user_id BIGINT UNSIGNED NOT NULL,
 role VARCHAR(20) NOT NULL,
 granted_by BIGINT UNSIGNED NULL,
 is_active BOOLEAN NOT NULL DEFAULT TRUE,
 created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
 updated_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
 PRIMARY KEY(id), UNIQUE KEY uq_ai_workflow_permission(workflow_id,user_id), KEY idx_ai_workflow_permission_user(user_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
CREATE TABLE IF NOT EXISTS ai_workflow_checkpoint (
 id CHAR(36) NOT NULL,
 workflow_execution_id CHAR(36) NOT NULL,
 checkpoint_type VARCHAR(20) NOT NULL DEFAULT 'manual',
 name VARCHAR(100) NOT NULL DEFAULT '',
 description TEXT NOT NULL,
 context_data JSON NOT NULL,
 node_states JSON NOT NULL,
 created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
 PRIMARY KEY(id), KEY idx_ai_workflow_checkpoint_execution(workflow_execution_id,created_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
CREATE TABLE IF NOT EXISTS ai_workflow_interaction (
 id CHAR(36) NOT NULL,
 workflow_execution_id CHAR(36) NOT NULL,
 interaction_type VARCHAR(30) NOT NULL,
 title VARCHAR(200) NOT NULL,
 status VARCHAR(20) NOT NULL DEFAULT 'pending',
 priority INT NOT NULL DEFAULT 1,
 input_data JSON NOT NULL,
 result JSON NOT NULL,
 comment TEXT NOT NULL,
 requester_id BIGINT UNSIGNED NULL,
 handler_id BIGINT UNSIGNED NULL,
 created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
 responded_at DATETIME(6) NULL,
 PRIMARY KEY(id), KEY idx_ai_workflow_interaction_execution(workflow_execution_id,created_at), KEY idx_ai_workflow_interaction_pending(handler_id,status)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
