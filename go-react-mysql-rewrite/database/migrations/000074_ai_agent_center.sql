CREATE TABLE IF NOT EXISTS ai_agent_operation (
 id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
 user_id BIGINT UNSIGNED NULL,
 agent_id VARCHAR(100) NOT NULL,
 action_id VARCHAR(100) NOT NULL,
 params JSON NOT NULL,
 result JSON NOT NULL,
 status VARCHAR(20) NOT NULL DEFAULT 'executed',
 can_rollback BOOLEAN NOT NULL DEFAULT FALSE,
 created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
 executed_at DATETIME(6) NULL,
 rolled_back_by BIGINT UNSIGNED NULL,
 rolled_back_at DATETIME(6) NULL,
 PRIMARY KEY(id), KEY idx_ai_agent_operation_user(user_id,created_at), KEY idx_ai_agent_operation_agent(agent_id,created_at),
 CONSTRAINT fk_ai_agent_operation_user FOREIGN KEY(user_id) REFERENCES mimu_admin(id) ON DELETE SET NULL,
 CONSTRAINT fk_ai_agent_operation_rollback_user FOREIGN KEY(rolled_back_by) REFERENCES mimu_admin(id) ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
