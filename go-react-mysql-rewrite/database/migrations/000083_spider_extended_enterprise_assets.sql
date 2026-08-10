-- Specialized enterprise records added after the fixed legacy dossier sections.
-- Every table mirrors EnterpriseRecord provenance and retry semantics in Django.
CREATE TABLE IF NOT EXISTS spider_enterprise_software_copyright (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT, profile_id BIGINT UNSIGNED NOT NULL, source_document_id BIGINT UNSIGNED NULL, source_record_key VARCHAR(255) NULL, source_url VARCHAR(1000) NOT NULL DEFAULT '', observed_at DATETIME(6) NULL,
  name VARCHAR(500) NOT NULL, short_name VARCHAR(255) NOT NULL DEFAULT '', version VARCHAR(100) NOT NULL DEFAULT '', registration_number VARCHAR(100) NOT NULL DEFAULT '', classification_number VARCHAR(100) NOT NULL DEFAULT '', development_date DATE NULL, first_publication_date DATE NULL, approval_date DATE NULL, copyright_owner VARCHAR(500) NOT NULL DEFAULT '', status VARCHAR(100) NOT NULL DEFAULT '', extra_fields JSON NOT NULL,
  created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6), updated_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6), PRIMARY KEY(id),
  UNIQUE KEY uq_spider_soft_copy_retry(profile_id,source_document_id,source_record_key), KEY idx_spider_soft_copy_reg(profile_id,registration_number),
  CONSTRAINT fk_spider_soft_copy_profile FOREIGN KEY(profile_id) REFERENCES spider_enterprise_profile(id) ON DELETE CASCADE, CONSTRAINT fk_spider_soft_copy_document FOREIGN KEY(source_document_id) REFERENCES spider_source_document(id) ON DELETE SET NULL, CONSTRAINT chk_spider_soft_copy_source CHECK((source_document_id IS NULL AND source_record_key IS NULL) OR (source_document_id IS NOT NULL AND source_record_key IS NOT NULL))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS spider_enterprise_patent (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT, profile_id BIGINT UNSIGNED NOT NULL, source_document_id BIGINT UNSIGNED NULL, source_record_key VARCHAR(255) NULL, source_url VARCHAR(1000) NOT NULL DEFAULT '', observed_at DATETIME(6) NULL,
  name VARCHAR(500) NOT NULL, patent_type VARCHAR(100) NOT NULL DEFAULT '', application_number VARCHAR(100) NOT NULL DEFAULT '', publication_number VARCHAR(100) NOT NULL DEFAULT '', application_date DATE NULL, publication_date DATE NULL, grant_date DATE NULL, applicant VARCHAR(500) NOT NULL DEFAULT '', inventor VARCHAR(500) NOT NULL DEFAULT '', legal_status VARCHAR(100) NOT NULL DEFAULT '', ipc_classification VARCHAR(255) NOT NULL DEFAULT '', extra_fields JSON NOT NULL,
  created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6), updated_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6), PRIMARY KEY(id),
  UNIQUE KEY uq_spider_patent_retry(profile_id,source_document_id,source_record_key), KEY idx_spider_patent_app(profile_id,application_number),
  CONSTRAINT fk_spider_patent_profile FOREIGN KEY(profile_id) REFERENCES spider_enterprise_profile(id) ON DELETE CASCADE, CONSTRAINT fk_spider_patent_document FOREIGN KEY(source_document_id) REFERENCES spider_source_document(id) ON DELETE SET NULL, CONSTRAINT chk_spider_patent_source CHECK((source_document_id IS NULL AND source_record_key IS NULL) OR (source_document_id IS NOT NULL AND source_record_key IS NOT NULL))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS spider_enterprise_trademark (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT, profile_id BIGINT UNSIGNED NOT NULL, source_document_id BIGINT UNSIGNED NULL, source_record_key VARCHAR(255) NULL, source_url VARCHAR(1000) NOT NULL DEFAULT '', observed_at DATETIME(6) NULL,
  name VARCHAR(500) NOT NULL, application_number VARCHAR(100) NOT NULL DEFAULT '', registration_number VARCHAR(100) NOT NULL DEFAULT '', international_class VARCHAR(100) NOT NULL DEFAULT '', application_date DATE NULL, preliminary_announcement_date DATE NULL, registration_announcement_date DATE NULL, exclusive_right_period VARCHAR(255) NOT NULL DEFAULT '', applicant VARCHAR(500) NOT NULL DEFAULT '', status VARCHAR(100) NOT NULL DEFAULT '', image_url VARCHAR(1000) NOT NULL DEFAULT '', extra_fields JSON NOT NULL,
  created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6), updated_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6), PRIMARY KEY(id),
  UNIQUE KEY uq_spider_trademark_retry(profile_id,source_document_id,source_record_key), KEY idx_spider_trademark_reg(profile_id,registration_number),
  CONSTRAINT fk_spider_trademark_profile FOREIGN KEY(profile_id) REFERENCES spider_enterprise_profile(id) ON DELETE CASCADE, CONSTRAINT fk_spider_trademark_document FOREIGN KEY(source_document_id) REFERENCES spider_source_document(id) ON DELETE SET NULL, CONSTRAINT chk_spider_trademark_source CHECK((source_document_id IS NULL AND source_record_key IS NULL) OR (source_document_id IS NOT NULL AND source_record_key IS NOT NULL))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS spider_enterprise_app_store_listing (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT, profile_id BIGINT UNSIGNED NOT NULL, source_document_id BIGINT UNSIGNED NULL, source_record_key VARCHAR(255) NULL, source_url VARCHAR(1000) NOT NULL DEFAULT '', observed_at DATETIME(6) NULL,
  name VARCHAR(255) NOT NULL, package_id VARCHAR(255) NOT NULL DEFAULT '', platform VARCHAR(50) NOT NULL DEFAULT '', marketplace VARCHAR(100) NOT NULL DEFAULT '', developer VARCHAR(500) NOT NULL DEFAULT '', category VARCHAR(100) NOT NULL DEFAULT '', version VARCHAR(100) NOT NULL DEFAULT '', release_date DATE NULL, updated_date DATE NULL, download_count VARCHAR(100) NOT NULL DEFAULT '', rating VARCHAR(50) NOT NULL DEFAULT '', status VARCHAR(100) NOT NULL DEFAULT '', detail_url VARCHAR(1000) NOT NULL DEFAULT '', extra_fields JSON NOT NULL,
  created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6), updated_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6), PRIMARY KEY(id),
  UNIQUE KEY uq_spider_app_listing_retry(profile_id,source_document_id,source_record_key), KEY idx_spider_app_listing_market(profile_id,marketplace,package_id),
  CONSTRAINT fk_spider_app_listing_profile FOREIGN KEY(profile_id) REFERENCES spider_enterprise_profile(id) ON DELETE CASCADE, CONSTRAINT fk_spider_app_listing_document FOREIGN KEY(source_document_id) REFERENCES spider_source_document(id) ON DELETE SET NULL, CONSTRAINT chk_spider_app_listing_source CHECK((source_document_id IS NULL AND source_record_key IS NULL) OR (source_document_id IS NOT NULL AND source_record_key IS NOT NULL))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS spider_enterprise_relationship (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT, profile_id BIGINT UNSIGNED NOT NULL, source_document_id BIGINT UNSIGNED NULL, source_record_key VARCHAR(255) NULL, source_url VARCHAR(1000) NOT NULL DEFAULT '', observed_at DATETIME(6) NULL,
  relationship_type VARCHAR(50) NOT NULL DEFAULT 'other', name VARCHAR(500) NOT NULL, unified_credit_code VARCHAR(32) NOT NULL DEFAULT '', legal_person VARCHAR(100) NOT NULL DEFAULT '', ownership_ratio DECIMAL(7,4) NULL, subscribed_capital VARCHAR(100) NOT NULL DEFAULT '', invested_amount VARCHAR(100) NOT NULL DEFAULT '', status VARCHAR(100) NOT NULL DEFAULT '', address VARCHAR(500) NOT NULL DEFAULT '', extra_fields JSON NOT NULL,
  created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6), updated_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6), PRIMARY KEY(id),
  UNIQUE KEY uq_spider_relationship_retry(profile_id,source_document_id,source_record_key), KEY idx_spider_relationship_type(profile_id,relationship_type), KEY idx_spider_relationship_name(profile_id,name),
  CONSTRAINT fk_spider_relationship_profile FOREIGN KEY(profile_id) REFERENCES spider_enterprise_profile(id) ON DELETE CASCADE, CONSTRAINT fk_spider_relationship_document FOREIGN KEY(source_document_id) REFERENCES spider_source_document(id) ON DELETE SET NULL, CONSTRAINT chk_spider_relationship_source CHECK((source_document_id IS NULL AND source_record_key IS NULL) OR (source_document_id IS NOT NULL AND source_record_key IS NOT NULL)), CONSTRAINT chk_spider_relationship_ratio CHECK(ownership_ratio IS NULL OR (ownership_ratio >= 0 AND ownership_ratio <= 100))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS spider_enterprise_annual_report (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT, profile_id BIGINT UNSIGNED NOT NULL, source_document_id BIGINT UNSIGNED NULL, source_record_key VARCHAR(255) NULL, source_url VARCHAR(1000) NOT NULL DEFAULT '', observed_at DATETIME(6) NULL,
  report_year SMALLINT UNSIGNED NOT NULL, report_date DATE NULL, assets VARCHAR(100) NOT NULL DEFAULT '', liabilities VARCHAR(100) NOT NULL DEFAULT '', revenue VARCHAR(100) NOT NULL DEFAULT '', profit VARCHAR(100) NOT NULL DEFAULT '', tax VARCHAR(100) NOT NULL DEFAULT '', employee_count INT UNSIGNED NULL, social_security_count INT UNSIGNED NULL, websites JSON NOT NULL, status VARCHAR(100) NOT NULL DEFAULT '', extra_fields JSON NOT NULL,
  created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6), updated_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6), PRIMARY KEY(id),
  UNIQUE KEY uq_spider_annual_retry(profile_id,source_document_id,source_record_key), KEY idx_spider_annual_year(profile_id,report_year),
  CONSTRAINT fk_spider_annual_profile FOREIGN KEY(profile_id) REFERENCES spider_enterprise_profile(id) ON DELETE CASCADE, CONSTRAINT fk_spider_annual_document FOREIGN KEY(source_document_id) REFERENCES spider_source_document(id) ON DELETE SET NULL, CONSTRAINT chk_spider_annual_source CHECK((source_document_id IS NULL AND source_record_key IS NULL) OR (source_document_id IS NOT NULL AND source_record_key IS NOT NULL))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS spider_enterprise_legal_risk (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT, profile_id BIGINT UNSIGNED NOT NULL, source_document_id BIGINT UNSIGNED NULL, source_record_key VARCHAR(255) NULL, source_url VARCHAR(1000) NOT NULL DEFAULT '', observed_at DATETIME(6) NULL,
  risk_type VARCHAR(50) NOT NULL, title VARCHAR(500) NOT NULL, case_number VARCHAR(255) NOT NULL DEFAULT '', court VARCHAR(255) NOT NULL DEFAULT '', filing_date DATE NULL, decision_date DATE NULL, amount VARCHAR(100) NOT NULL DEFAULT '', subject VARCHAR(500) NOT NULL DEFAULT '', status VARCHAR(100) NOT NULL DEFAULT '', content LONGTEXT NOT NULL, extra_fields JSON NOT NULL,
  created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6), updated_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6), PRIMARY KEY(id),
  UNIQUE KEY uq_spider_legal_risk_retry(profile_id,source_document_id,source_record_key), KEY idx_spider_legal_risk_type(profile_id,risk_type), KEY idx_spider_legal_risk_date(profile_id,decision_date),
  CONSTRAINT fk_spider_legal_risk_profile FOREIGN KEY(profile_id) REFERENCES spider_enterprise_profile(id) ON DELETE CASCADE, CONSTRAINT fk_spider_legal_risk_document FOREIGN KEY(source_document_id) REFERENCES spider_source_document(id) ON DELETE SET NULL, CONSTRAINT chk_spider_legal_risk_source CHECK((source_document_id IS NULL AND source_record_key IS NULL) OR (source_document_id IS NOT NULL AND source_record_key IS NOT NULL))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS spider_enterprise_web_asset (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT, profile_id BIGINT UNSIGNED NOT NULL, source_document_id BIGINT UNSIGNED NULL, source_record_key VARCHAR(255) NULL, source_url VARCHAR(1000) NOT NULL DEFAULT '', observed_at DATETIME(6) NULL,
  asset_type VARCHAR(30) NOT NULL DEFAULT 'other', name VARCHAR(500) NOT NULL, domain VARCHAR(255) NOT NULL DEFAULT '', url VARCHAR(1000) NOT NULL DEFAULT '', endpoint VARCHAR(500) NOT NULL DEFAULT '', provider VARCHAR(255) NOT NULL DEFAULT '', operator VARCHAR(255) NOT NULL DEFAULT '', asn VARCHAR(100) NOT NULL DEFAULT '', certificate_issuer VARCHAR(255) NOT NULL DEFAULT '', valid_from DATE NULL, valid_until DATE NULL, technology VARCHAR(500) NOT NULL DEFAULT '', status VARCHAR(100) NOT NULL DEFAULT '', extra_fields JSON NOT NULL,
  created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6), updated_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6), PRIMARY KEY(id),
  UNIQUE KEY uq_spider_web_asset_retry(profile_id,source_document_id,source_record_key), KEY idx_spider_web_asset_type(profile_id,asset_type), KEY idx_spider_web_asset_domain(profile_id,domain),
  CONSTRAINT fk_spider_web_asset_profile FOREIGN KEY(profile_id) REFERENCES spider_enterprise_profile(id) ON DELETE CASCADE, CONSTRAINT fk_spider_web_asset_document FOREIGN KEY(source_document_id) REFERENCES spider_source_document(id) ON DELETE SET NULL, CONSTRAINT chk_spider_web_asset_source CHECK((source_document_id IS NULL AND source_record_key IS NULL) OR (source_document_id IS NOT NULL AND source_record_key IS NOT NULL))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS spider_enterprise_public_channel (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT, profile_id BIGINT UNSIGNED NOT NULL, source_document_id BIGINT UNSIGNED NULL, source_record_key VARCHAR(255) NULL, source_url VARCHAR(1000) NOT NULL DEFAULT '', observed_at DATETIME(6) NULL,
  channel_type VARCHAR(50) NOT NULL, platform VARCHAR(100) NOT NULL DEFAULT '', name VARCHAR(255) NOT NULL, account_id VARCHAR(255) NOT NULL DEFAULT '', url VARCHAR(1000) NOT NULL DEFAULT '', followers VARCHAR(100) NOT NULL DEFAULT '', verified TINYINT(1) NULL, status VARCHAR(100) NOT NULL DEFAULT '', extra_fields JSON NOT NULL,
  created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6), updated_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6), PRIMARY KEY(id),
  UNIQUE KEY uq_spider_public_channel_retry(profile_id,source_document_id,source_record_key), KEY idx_spider_public_channel_type(profile_id,channel_type), KEY idx_spider_public_channel_platform(profile_id,platform),
  CONSTRAINT fk_spider_public_channel_profile FOREIGN KEY(profile_id) REFERENCES spider_enterprise_profile(id) ON DELETE CASCADE, CONSTRAINT fk_spider_public_channel_document FOREIGN KEY(source_document_id) REFERENCES spider_source_document(id) ON DELETE SET NULL, CONSTRAINT chk_spider_public_channel_source CHECK((source_document_id IS NULL AND source_record_key IS NULL) OR (source_document_id IS NOT NULL AND source_record_key IS NOT NULL))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
