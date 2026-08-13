CREATE TABLE IF NOT EXISTS finance_account (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  name VARCHAR(100) NOT NULL,
  account_type VARCHAR(20) NOT NULL DEFAULT 'bank',
  bank_name VARCHAR(100) NOT NULL DEFAULT '',
  account_no VARCHAR(100) NOT NULL DEFAULT '',
  currency VARCHAR(10) NOT NULL DEFAULT 'CNY',
  opening_balance DECIMAL(15,2) NOT NULL DEFAULT 0.00,
  current_balance DECIMAL(15,2) NOT NULL DEFAULT 0.00,
  status VARCHAR(20) NOT NULL DEFAULT 'active',
  create_time BIGINT UNSIGNED NOT NULL DEFAULT 0,
  remark TEXT NOT NULL,
  PRIMARY KEY (id),
  KEY idx_finance_account_status (status)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS finance_bank_transaction (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  account_id BIGINT UNSIGNED NOT NULL,
  transaction_date DATETIME NOT NULL,
  direction VARCHAR(10) NOT NULL,
  amount DECIMAL(15,2) NOT NULL,
  counterparty VARCHAR(100) NOT NULL DEFAULT '',
  transaction_no VARCHAR(100) NOT NULL DEFAULT '',
  purpose VARCHAR(200) NOT NULL DEFAULT '',
  match_status VARCHAR(20) NOT NULL DEFAULT 'unmatched',
  related_type VARCHAR(30) NOT NULL DEFAULT '',
  related_id BIGINT NOT NULL DEFAULT 0,
  create_time BIGINT UNSIGNED NOT NULL DEFAULT 0,
  remark TEXT NOT NULL,
  PRIMARY KEY (id),
  KEY idx_finance_bank_transaction_account_date (account_id, transaction_date),
  KEY idx_finance_bank_transaction_no (account_id, transaction_no)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS finance_bank_reconciliation (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  account_id BIGINT UNSIGNED NOT NULL,
  period VARCHAR(20) NOT NULL,
  book_balance DECIMAL(15,2) NOT NULL DEFAULT 0.00,
  bank_balance DECIMAL(15,2) NOT NULL DEFAULT 0.00,
  difference_amount DECIMAL(15,2) NOT NULL DEFAULT 0.00,
  status VARCHAR(20) NOT NULL DEFAULT 'draft',
  reconciled_by BIGINT NOT NULL DEFAULT 0,
  reconciled_time BIGINT NOT NULL DEFAULT 0,
  create_time BIGINT UNSIGNED NOT NULL DEFAULT 0,
  remark LONGTEXT NOT NULL,
  PRIMARY KEY (id),
  UNIQUE KEY uk_finance_bank_reconciliation_account_period (account_id, period),
  KEY idx_finance_bank_reconciliation_status (status)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
