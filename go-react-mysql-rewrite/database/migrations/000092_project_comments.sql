CREATE TABLE IF NOT EXISTS `comment` (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  content_type VARCHAR(50) NOT NULL DEFAULT 'project',
  object_id BIGINT UNSIGNED NOT NULL,
  user_id BIGINT UNSIGNED NOT NULL,
  content TEXT NOT NULL,
  parent_id BIGINT UNSIGNED NULL,
  create_time DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  update_time DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
  delete_time DATETIME(6) NULL,
  PRIMARY KEY (id),
  KEY idx_comment_object_active (content_type, object_id, delete_time, create_time),
  KEY idx_comment_parent_active (parent_id, delete_time, create_time),
  KEY idx_comment_user_active (user_id, delete_time),
  CONSTRAINT fk_comment_user FOREIGN KEY (user_id) REFERENCES mimu_admin (id) ON DELETE CASCADE,
  CONSTRAINT fk_comment_parent FOREIGN KEY (parent_id) REFERENCES `comment` (id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
