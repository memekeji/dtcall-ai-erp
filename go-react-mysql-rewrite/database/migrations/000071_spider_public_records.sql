CREATE TABLE IF NOT EXISTS spider_enterprise_public_record (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  profile_id BIGINT UNSIGNED NOT NULL,
  category VARCHAR(64) NOT NULL,
  title VARCHAR(500) NOT NULL,
  record_date DATE NULL,
  source_document_id BIGINT UNSIGNED NULL,
  counterparty VARCHAR(500) NOT NULL DEFAULT '',
  content LONGTEXT NOT NULL,
  extra_fields JSON NOT NULL,
  created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  updated_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
  PRIMARY KEY (id),
  KEY idx_spider_public_record_profile (profile_id, category, record_date),
  KEY idx_spider_public_record_category (category, record_date),
  CONSTRAINT fk_spider_public_record_profile FOREIGN KEY (profile_id) REFERENCES spider_enterprise_profile(id) ON DELETE CASCADE,
  CONSTRAINT fk_spider_public_record_document FOREIGN KEY (source_document_id) REFERENCES spider_source_document(id) ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
