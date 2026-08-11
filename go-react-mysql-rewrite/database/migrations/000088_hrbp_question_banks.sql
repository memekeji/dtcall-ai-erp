CREATE TABLE IF NOT EXISTS hrbp_question_bank_group (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  name VARCHAR(200) NOT NULL,
  position_id BIGINT UNSIGNED NULL,
  function_tags JSON NOT NULL,
  difficulty VARCHAR(10) NOT NULL DEFAULT 'medium',
  tags JSON NOT NULL,
  description TEXT NOT NULL,
  is_active TINYINT(1) NOT NULL DEFAULT 1,
  creator_id BIGINT UNSIGNED NULL,
  created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  updated_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
  PRIMARY KEY (id),
  KEY idx_hrbp_question_bank_position (position_id),
  KEY idx_hrbp_question_bank_active (is_active)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

ALTER TABLE hrbp_exam_question ADD COLUMN bank_group_id BIGINT UNSIGNED NULL;
ALTER TABLE hrbp_exam_question ADD KEY idx_hrbp_question_bank (bank_group_id, sort_order);
