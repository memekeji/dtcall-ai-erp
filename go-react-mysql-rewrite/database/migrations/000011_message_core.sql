CREATE TABLE IF NOT EXISTS message_category (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  name VARCHAR(50) NOT NULL,
  code VARCHAR(30) NOT NULL,
  type VARCHAR(20) NOT NULL,
  icon VARCHAR(50) NOT NULL DEFAULT 'layui-icon-notice',
  description VARCHAR(200) NOT NULL DEFAULT '',
  sort_order INT NOT NULL DEFAULT 0,
  is_active TINYINT(1) NOT NULL DEFAULT 1,
  created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  PRIMARY KEY (id),
  UNIQUE KEY uk_message_category_code (code),
  KEY idx_message_category_active_sort (is_active, sort_order, id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE IF NOT EXISTS message (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  category_id BIGINT UNSIGNED NULL,
  user_id BIGINT UNSIGNED NULL,
  sender_id BIGINT UNSIGNED NULL,
  title VARCHAR(200) NOT NULL,
  content TEXT NOT NULL,
  priority INT NOT NULL DEFAULT 2,
  is_broadcast TINYINT(1) NOT NULL DEFAULT 0,
  target_users TEXT NOT NULL,
  target_departments TEXT NOT NULL,
  related_object_type VARCHAR(100) NOT NULL DEFAULT '',
  related_object_id BIGINT NULL,
  action_url VARCHAR(500) NOT NULL DEFAULT '',
  expire_time DATETIME(6) NULL,
  is_active TINYINT(1) NOT NULL DEFAULT 1,
  ai_summary TEXT NULL,
  ai_suggested_replies JSON NULL,
  created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  PRIMARY KEY (id),
  KEY idx_message_created_at (created_at),
  KEY idx_message_active (is_active),
  KEY idx_message_related_object (related_object_type, related_object_id),
  CONSTRAINT fk_message_category FOREIGN KEY (category_id) REFERENCES message_category (id) ON DELETE SET NULL,
  CONSTRAINT fk_message_user FOREIGN KEY (user_id) REFERENCES mimu_admin (id) ON DELETE CASCADE,
  CONSTRAINT fk_message_sender FOREIGN KEY (sender_id) REFERENCES mimu_admin (id) ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE IF NOT EXISTS message_user_relation (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  message_id BIGINT UNSIGNED NOT NULL,
  user_id BIGINT UNSIGNED NOT NULL,
  is_read TINYINT(1) NOT NULL DEFAULT 0,
  is_starred TINYINT(1) NOT NULL DEFAULT 0,
  read_time DATETIME(6) NULL,
  created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  PRIMARY KEY (id),
  UNIQUE KEY uk_message_user_relation (message_id, user_id),
  KEY idx_message_user_read (user_id, is_read),
  KEY idx_message_user_starred (user_id, is_starred),
  CONSTRAINT fk_message_relation_message FOREIGN KEY (message_id) REFERENCES message (id) ON DELETE CASCADE,
  CONSTRAINT fk_message_relation_user FOREIGN KEY (user_id) REFERENCES mimu_admin (id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
