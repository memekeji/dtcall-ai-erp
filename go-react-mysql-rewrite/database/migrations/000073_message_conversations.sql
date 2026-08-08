CREATE TABLE IF NOT EXISTS message_conversation (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  conversation_type VARCHAR(20) NOT NULL,
  name VARCHAR(120) NOT NULL DEFAULT '',
  direct_key VARCHAR(120) NULL,
  owner_id BIGINT UNSIGNED NULL,
  created_by BIGINT UNSIGNED NULL,
  last_message_id BIGINT UNSIGNED NULL,
  last_message_at DATETIME(6) NULL,
  metadata JSON NOT NULL,
  is_active TINYINT(1) NOT NULL DEFAULT 1,
  created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  updated_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
  PRIMARY KEY (id),
  UNIQUE KEY uk_message_conversation_direct_key (direct_key),
  KEY idx_message_conversation_type_active (conversation_type,is_active),
  KEY idx_message_conversation_last_time (last_message_at),
  CONSTRAINT fk_message_conversation_owner FOREIGN KEY (owner_id) REFERENCES mimu_admin(id) ON DELETE SET NULL,
  CONSTRAINT fk_message_conversation_creator FOREIGN KEY (created_by) REFERENCES mimu_admin(id) ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE IF NOT EXISTS message_conversation_member (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  conversation_id BIGINT UNSIGNED NOT NULL,
  user_id BIGINT UNSIGNED NOT NULL,
  role VARCHAR(20) NOT NULL DEFAULT 'member',
  is_muted TINYINT(1) NOT NULL DEFAULT 0,
  is_pinned TINYINT(1) NOT NULL DEFAULT 0,
  is_archived TINYINT(1) NOT NULL DEFAULT 0,
  last_read_message_id BIGINT UNSIGNED NULL,
  last_read_at DATETIME(6) NULL,
  joined_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  left_at DATETIME(6) NULL,
  PRIMARY KEY (id),
  UNIQUE KEY uk_message_conversation_member (conversation_id,user_id),
  KEY idx_message_conversation_member_user (user_id,left_at),
  KEY idx_message_conversation_member_conversation (conversation_id,left_at),
  CONSTRAINT fk_message_conversation_member_conversation FOREIGN KEY (conversation_id) REFERENCES message_conversation(id) ON DELETE CASCADE,
  CONSTRAINT fk_message_conversation_member_user FOREIGN KEY (user_id) REFERENCES mimu_admin(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE IF NOT EXISTS message_conversation_message (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  conversation_id BIGINT UNSIGNED NOT NULL,
  sender_id BIGINT UNSIGNED NULL,
  message_type VARCHAR(20) NOT NULL DEFAULT 'text',
  content TEXT NOT NULL,
  metadata JSON NOT NULL,
  reply_to_id BIGINT UNSIGNED NULL,
  is_deleted TINYINT(1) NOT NULL DEFAULT 0,
  created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  updated_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
  PRIMARY KEY (id),
  KEY idx_message_conversation_message_time (conversation_id,created_at),
  KEY idx_message_conversation_message_sender (sender_id,created_at),
  CONSTRAINT fk_message_conversation_message_conversation FOREIGN KEY (conversation_id) REFERENCES message_conversation(id) ON DELETE CASCADE,
  CONSTRAINT fk_message_conversation_message_sender FOREIGN KEY (sender_id) REFERENCES mimu_admin(id) ON DELETE SET NULL,
  CONSTRAINT fk_message_conversation_message_reply FOREIGN KEY (reply_to_id) REFERENCES message_conversation_message(id) ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE IF NOT EXISTS message_conversation_receipt (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  message_id BIGINT UNSIGNED NOT NULL,
  user_id BIGINT UNSIGNED NOT NULL,
  status VARCHAR(20) NOT NULL DEFAULT 'delivered',
  delivered_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  read_at DATETIME(6) NULL,
  PRIMARY KEY (id),
  UNIQUE KEY uk_message_conversation_receipt (message_id,user_id),
  KEY idx_message_conversation_receipt_user (user_id,status),
  CONSTRAINT fk_message_conversation_receipt_message FOREIGN KEY (message_id) REFERENCES message_conversation_message(id) ON DELETE CASCADE,
  CONSTRAINT fk_message_conversation_receipt_user FOREIGN KEY (user_id) REFERENCES mimu_admin(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
