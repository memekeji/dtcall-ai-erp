CREATE TABLE IF NOT EXISTS personal_contact (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  name VARCHAR(100) NOT NULL,
  company VARCHAR(200) NOT NULL DEFAULT '',
  position VARCHAR(100) NOT NULL DEFAULT '',
  phone VARCHAR(20) NOT NULL DEFAULT '',
  mobile VARCHAR(20) NOT NULL DEFAULT '',
  email VARCHAR(254) NOT NULL DEFAULT '',
  address TEXT NOT NULL,
  notes TEXT NOT NULL,
  tags VARCHAR(200) NOT NULL DEFAULT '',
  is_important TINYINT(1) NOT NULL DEFAULT 0,
  user_id BIGINT UNSIGNED NOT NULL,
  created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  updated_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
  PRIMARY KEY (id),
  KEY idx_personal_contact_owner_name (user_id, is_important, name),
  KEY idx_personal_contact_search_email (user_id, email),
  CONSTRAINT fk_personal_contact_user
    FOREIGN KEY (user_id) REFERENCES mimu_admin (id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
