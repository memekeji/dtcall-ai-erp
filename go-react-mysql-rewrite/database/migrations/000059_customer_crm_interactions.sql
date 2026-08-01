CREATE TABLE IF NOT EXISTS mimu_customer_contact (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  customer_id INT UNSIGNED NOT NULL,
  contact_person VARCHAR(100) NOT NULL DEFAULT '', phone VARCHAR(100) NOT NULL DEFAULT '',
  is_primary TINYINT(1) NOT NULL DEFAULT 0, position VARCHAR(100) NULL, email VARCHAR(255) NULL,
  primary_customer_id INT UNSIGNED GENERATED ALWAYS AS (CASE WHEN is_primary = 1 THEN customer_id ELSE NULL END) STORED,
  create_time DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6), update_time DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
  PRIMARY KEY(id), UNIQUE KEY uk_customer_contact_primary(primary_customer_id), KEY idx_customer_contact_customer(customer_id,id),
  CONSTRAINT chk_customer_contact_channel CHECK (CHAR_LENGTH(TRIM(phone)) > 0 OR CHAR_LENGTH(TRIM(COALESCE(email,''))) > 0),
  CONSTRAINT fk_customer_contact_customer FOREIGN KEY(customer_id) REFERENCES mimu_customer(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
CREATE TABLE IF NOT EXISTS mimu_customer_follow_record (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT, customer_id INT UNSIGNED NOT NULL, follow_type VARCHAR(20) NOT NULL, content TEXT NOT NULL, follow_user_id BIGINT UNSIGNED NOT NULL,
  follow_time DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6), next_follow_time DATETIME(6) NULL, create_time DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6), update_time DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6), delete_time BIGINT UNSIGNED NOT NULL DEFAULT 0,
  PRIMARY KEY(id), KEY idx_customer_follow_record(customer_id,delete_time,follow_time), KEY idx_customer_follow_user(follow_user_id,follow_time),
  CONSTRAINT chk_customer_follow_type CHECK(follow_type IN ('phone','visit','email','meeting','other')),
  CONSTRAINT fk_customer_follow_customer FOREIGN KEY(customer_id) REFERENCES mimu_customer(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
CREATE TABLE IF NOT EXISTS mimu_customer_call_record (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT, customer_id INT UNSIGNED NULL, customer_name VARCHAR(255) NULL, phone VARCHAR(20) NOT NULL, call_time DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6), duration INT NOT NULL DEFAULT 0, status TINYINT NOT NULL DEFAULT 0, call_count INT NOT NULL DEFAULT 0, flow_id VARCHAR(100) NULL, remark TEXT NULL, create_user_id BIGINT UNSIGNED NOT NULL, update_time DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
  PRIMARY KEY(id), KEY idx_customer_call_user_time(create_user_id,call_time), KEY idx_customer_call_customer(customer_id,call_time),
  CONSTRAINT chk_customer_call_status CHECK(status IN (0,1,2,3)), CONSTRAINT chk_customer_call_duration CHECK(duration >= 0), CONSTRAINT chk_customer_call_count CHECK(call_count >= 0),
  CONSTRAINT fk_customer_call_customer FOREIGN KEY(customer_id) REFERENCES mimu_customer(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
ALTER TABLE mimu_customer ADD COLUMN IF NOT EXISTS follow_time BIGINT UNSIGNED NOT NULL DEFAULT 0, ADD COLUMN IF NOT EXISTS next_time BIGINT UNSIGNED NOT NULL DEFAULT 0;
