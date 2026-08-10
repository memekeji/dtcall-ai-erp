CREATE TABLE IF NOT EXISTS disk_share (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  share_type VARCHAR(10) NOT NULL,
  file_id BIGINT UNSIGNED NULL,
  folder_id BIGINT UNSIGNED NULL,
  share_code VARCHAR(32) NOT NULL,
  password VARCHAR(128) NOT NULL DEFAULT '',
  creator_id BIGINT UNSIGNED NOT NULL,
  expire_time DATETIME(6) NULL,
  permission_type VARCHAR(10) NOT NULL DEFAULT 'download',
  allow_download TINYINT(1) NOT NULL DEFAULT 1,
  allow_preview TINYINT(1) NOT NULL DEFAULT 1,
  allow_copy TINYINT(1) NOT NULL DEFAULT 1,
  allow_screenshot TINYINT(1) NOT NULL DEFAULT 1,
  access_limit INT NOT NULL DEFAULT 0,
  access_count INT NOT NULL DEFAULT 0,
  download_limit INT NOT NULL DEFAULT 0,
  download_count INT NOT NULL DEFAULT 0,
  copy_count INT NOT NULL DEFAULT 0,
  copy_blocked_count INT NOT NULL DEFAULT 0,
  screenshot_count INT NOT NULL DEFAULT 0,
  screenshot_blocked_count INT NOT NULL DEFAULT 0,
  visitor_ips TEXT NOT NULL,
  is_active TINYINT(1) NOT NULL DEFAULT 1,
  create_time DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  update_time DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
  PRIMARY KEY (id),
  UNIQUE KEY uk_disk_share_code (share_code),
  KEY idx_disk_share_creator (creator_id, is_active),
  KEY idx_disk_share_file (file_id),
  KEY idx_disk_share_folder (folder_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE IF NOT EXISTS disk_file_shared_user (file_id BIGINT UNSIGNED NOT NULL,user_id BIGINT UNSIGNED NOT NULL,PRIMARY KEY(file_id,user_id),KEY idx_disk_file_shared_user_user(user_id)) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
CREATE TABLE IF NOT EXISTS disk_folder_shared_user (folder_id BIGINT UNSIGNED NOT NULL,user_id BIGINT UNSIGNED NOT NULL,PRIMARY KEY(folder_id,user_id),KEY idx_disk_folder_shared_user_user(user_id)) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
CREATE TABLE IF NOT EXISTS disk_file_shared_department (file_id BIGINT UNSIGNED NOT NULL,department_id BIGINT UNSIGNED NOT NULL,PRIMARY KEY(file_id,department_id),KEY idx_disk_file_shared_department_dept(department_id)) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
CREATE TABLE IF NOT EXISTS disk_folder_shared_department (folder_id BIGINT UNSIGNED NOT NULL,department_id BIGINT UNSIGNED NOT NULL,PRIMARY KEY(folder_id,department_id),KEY idx_disk_folder_shared_department_dept(department_id)) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
