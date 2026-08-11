CREATE TABLE IF NOT EXISTS hrbp_exam_auto_generation_rule (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  name VARCHAR(200) NOT NULL,
  description TEXT NOT NULL,
  total_questions INT NOT NULL DEFAULT 20,
  total_score DECIMAL(6,2) NOT NULL DEFAULT 100.00,
  difficulty_distribution JSON NOT NULL,
  question_type_distribution JSON NOT NULL,
  tag_requirements JSON NOT NULL,
  position_filter_id BIGINT UNSIGNED NULL,
  status VARCHAR(20) NOT NULL DEFAULT 'draft',
  creator_id BIGINT UNSIGNED NULL,
  created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  updated_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
  PRIMARY KEY (id), KEY idx_hrbp_auto_rule_status (status), KEY idx_hrbp_auto_rule_position (position_filter_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS hrbp_exam_auto_generation_rule_group (
  rule_id BIGINT UNSIGNED NOT NULL,
  group_id BIGINT UNSIGNED NOT NULL,
  PRIMARY KEY (rule_id, group_id), KEY idx_hrbp_auto_rule_group (group_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
