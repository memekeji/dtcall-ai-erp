-- 补齐工作流交互模型字段及模板表
ALTER TABLE ai_workflow_interaction
    MODIFY COLUMN priority VARCHAR(20) NOT NULL DEFAULT 'normal',
    ADD COLUMN description TEXT NULL,
    ADD COLUMN input_schema JSON NULL,
    ADD COLUMN node_execution_id CHAR(36) NULL,
    ADD COLUMN timeout INT NOT NULL DEFAULT 3600;

CREATE TABLE IF NOT EXISTS ai_workflow_interaction_template (
    id CHAR(36) NOT NULL,
    name VARCHAR(100) NOT NULL,
    description TEXT NOT NULL,
    interaction_type VARCHAR(20) NOT NULL,
    input_schema JSON NOT NULL,
    default_title VARCHAR(200) NOT NULL,
    default_description TEXT NOT NULL,
    default_timeout INT NOT NULL DEFAULT 3600,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    updated_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
    PRIMARY KEY (id),
    KEY idx_ai_workflow_interaction_template_active (is_active, name)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
