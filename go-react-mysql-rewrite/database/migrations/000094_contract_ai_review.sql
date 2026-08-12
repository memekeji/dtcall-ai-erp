CREATE TABLE IF NOT EXISTS contract_ai_review (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  contract_id BIGINT UNSIGNED NOT NULL,
  review_version INT NOT NULL DEFAULT 1,
  review_type VARCHAR(20) NOT NULL DEFAULT 'full',
  overall_risk_level VARCHAR(20) NOT NULL DEFAULT 'unknown',
  overall_summary TEXT NOT NULL,
  contract_info JSON NOT NULL,
  clause_reviews JSON NOT NULL,
  review_conclusion JSON NOT NULL,
  final_recommendation TEXT NOT NULL,
  data_cross_check JSON NOT NULL,
  is_latest TINYINT(1) NOT NULL DEFAULT 1,
  reviewed_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  PRIMARY KEY (id),
  KEY idx_contract_ai_review_history (contract_id, reviewed_at),
  KEY idx_contract_ai_review_latest (contract_id, is_latest)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
