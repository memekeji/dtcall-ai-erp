CREATE TABLE IF NOT EXISTS spider_enterprise_profile (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  name VARCHAR(255) NOT NULL,
  normalized_name VARCHAR(255) NOT NULL,
  unified_credit_code VARCHAR(32) NULL,
  legal_person VARCHAR(100) NOT NULL DEFAULT '',
  registered_address VARCHAR(500) NOT NULL DEFAULT '',
  website VARCHAR(1000) NOT NULL DEFAULT '',
  filing_domain VARCHAR(255) NOT NULL DEFAULT '',
  completeness DECIMAL(5,4) NOT NULL DEFAULT 0,
  confidence DECIMAL(5,4) NOT NULL DEFAULT 0,
  marketing_eligible TINYINT(1) NOT NULL DEFAULT 0,
  created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  updated_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
  PRIMARY KEY (id), UNIQUE KEY uq_spider_profile_credit_code (unified_credit_code), KEY idx_spider_profile_name (normalized_name), KEY idx_spider_profile_domain (filing_domain),
  CONSTRAINT chk_spider_profile_completeness CHECK(completeness BETWEEN 0 AND 1), CONSTRAINT chk_spider_profile_confidence CHECK(confidence BETWEEN 0 AND 1)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS spider_source_document (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  source_key VARCHAR(100) NOT NULL,
  source_url VARCHAR(1000) NOT NULL,
  source_record_key VARCHAR(255) NOT NULL DEFAULT '',
  identity_hash CHAR(64) NOT NULL,
  content_hash VARCHAR(128) NOT NULL,
  status VARCHAR(20) NOT NULL DEFAULT 'fetched',
  content_text LONGTEXT NOT NULL,
  observed_at DATETIME(6) NOT NULL,
  created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  updated_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
  PRIMARY KEY (id), UNIQUE KEY uq_spider_document_identity (identity_hash), KEY idx_spider_document_status (status,observed_at), KEY idx_spider_document_source_record (source_key,source_record_key)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS spider_resolution_review (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  source_document_id BIGINT UNSIGNED NULL,
  candidate_profile_id BIGINT UNSIGNED NULL,
  resolved_profile_id BIGINT UNSIGNED NULL,
  identity_json JSON NOT NULL,
  status VARCHAR(20) NOT NULL DEFAULT 'pending',
  reason VARCHAR(100) NOT NULL,
  score DECIMAL(5,4) NOT NULL DEFAULT 0,
  hard_conflict TINYINT(1) NOT NULL DEFAULT 0,
  created_by_id BIGINT UNSIGNED NULL,
  resolved_by_id BIGINT UNSIGNED NULL,
  created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  resolved_at DATETIME(6) NULL,
  PRIMARY KEY (id), KEY idx_spider_review_status (status,created_at),
  CONSTRAINT fk_spider_review_document FOREIGN KEY(source_document_id) REFERENCES spider_source_document(id) ON DELETE SET NULL,
  CONSTRAINT fk_spider_review_candidate FOREIGN KEY(candidate_profile_id) REFERENCES spider_enterprise_profile(id) ON DELETE SET NULL,
  CONSTRAINT fk_spider_review_resolved FOREIGN KEY(resolved_profile_id) REFERENCES spider_enterprise_profile(id) ON DELETE SET NULL,
  CONSTRAINT fk_spider_review_creator FOREIGN KEY(created_by_id) REFERENCES mimu_admin(id) ON DELETE SET NULL,
  CONSTRAINT fk_spider_review_resolver FOREIGN KEY(resolved_by_id) REFERENCES mimu_admin(id) ON DELETE SET NULL,
  CONSTRAINT chk_spider_review_status CHECK(status IN ('pending','approved','rejected'))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
