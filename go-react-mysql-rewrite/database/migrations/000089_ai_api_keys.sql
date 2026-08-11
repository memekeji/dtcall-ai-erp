CREATE TABLE IF NOT EXISTS ai_api_key (
 id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
 key_id VARCHAR(32) NOT NULL,
 key_hash CHAR(64) NOT NULL,
 user_id BIGINT UNSIGNED NOT NULL,
 workflow_ids JSON NOT NULL,
 permissions JSON NOT NULL,
 rate_limit INT UNSIGNED NOT NULL DEFAULT 100,
 created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
 expires_at DATETIME(6) NULL,
 last_used_at DATETIME(6) NULL,
 revoked_at DATETIME(6) NULL,
 is_active BOOLEAN NOT NULL DEFAULT TRUE,
 PRIMARY KEY(id),
 UNIQUE KEY uq_ai_api_key_id(key_id),
 KEY idx_ai_api_key_user_active(user_id,is_active,created_at),
 CONSTRAINT fk_ai_api_key_user FOREIGN KEY(user_id) REFERENCES mimu_admin(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
