CREATE TABLE IF NOT EXISTS notification_preference (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  user_id BIGINT UNSIGNED NOT NULL,
  enable_email TINYINT(1) NOT NULL DEFAULT 1,
  enable_browser TINYINT(1) NOT NULL DEFAULT 1,
  quiet_hours_start TIME NULL,
  quiet_hours_end TIME NULL,
  notify_announcement TINYINT(1) NOT NULL DEFAULT 1,
  notify_approval TINYINT(1) NOT NULL DEFAULT 1,
  notify_task TINYINT(1) NOT NULL DEFAULT 1,
  notify_comment TINYINT(1) NOT NULL DEFAULT 1,
  notify_system TINYINT(1) NOT NULL DEFAULT 1,
  created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  updated_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
  PRIMARY KEY (id),
  UNIQUE KEY uk_notification_preference_user (user_id),
  CONSTRAINT fk_notification_preference_user FOREIGN KEY (user_id) REFERENCES mimu_admin(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
