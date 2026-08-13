CREATE TABLE IF NOT EXISTS mimu_customer_order (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  customer_id BIGINT UNSIGNED NOT NULL,
  contract_id BIGINT NULL,
  order_number VARCHAR(100) NOT NULL,
  product_name VARCHAR(255) NOT NULL DEFAULT '',
  amount DECIMAL(15,2) NOT NULL DEFAULT 0.00,
  order_date DATE NULL,
  status VARCHAR(20) NOT NULL DEFAULT 'pending',
  description TEXT NOT NULL,
  remark TEXT NOT NULL,
  finance_status VARCHAR(20) NOT NULL DEFAULT 'pending',
  invoice_request_status VARCHAR(20) NOT NULL DEFAULT 'none',
  invoice_request_time DATETIME NULL,
  invoice_request_user_id BIGINT NULL,
  create_user_id BIGINT NULL,
  create_time DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  update_time DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  delete_time BIGINT UNSIGNED NOT NULL DEFAULT 0,
  auto_generated TINYINT(1) NOT NULL DEFAULT 0,
  PRIMARY KEY (id),
  UNIQUE KEY uk_customer_order_number (order_number),
  KEY idx_customer_order_customer (customer_id),
  KEY idx_customer_order_invoice_request (invoice_request_status)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS finance_invoice_request (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  order_id BIGINT NOT NULL DEFAULT 0,
  applicant_id BIGINT NOT NULL DEFAULT 0,
  department_id BIGINT NOT NULL DEFAULT 0,
  amount DECIMAL(15,2) NOT NULL DEFAULT 0.00,
  invoice_type SMALLINT NOT NULL DEFAULT 2,
  invoice_title VARCHAR(200) NOT NULL DEFAULT '',
  tax_number VARCHAR(100) NOT NULL DEFAULT '',
  reason TEXT NOT NULL,
  status VARCHAR(20) NOT NULL DEFAULT 'pending',
  reviewer_id BIGINT NOT NULL DEFAULT 0,
  review_time BIGINT NOT NULL DEFAULT 0,
  review_comment TEXT NOT NULL,
  invoice_id BIGINT NOT NULL DEFAULT 0,
  invoice_time BIGINT NOT NULL DEFAULT 0,
  create_time BIGINT UNSIGNED NOT NULL DEFAULT 0,
  remark TEXT NOT NULL,
  PRIMARY KEY (id),
  KEY idx_finance_invoice_request_status (status),
  KEY idx_finance_invoice_request_order (order_id),
  KEY idx_finance_invoice_request_applicant (applicant_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

ALTER TABLE mimu_customer_order
  ADD COLUMN IF NOT EXISTS invoice_request_status VARCHAR(20) NOT NULL DEFAULT 'none',
  ADD COLUMN IF NOT EXISTS invoice_request_time DATETIME NULL,
  ADD COLUMN IF NOT EXISTS invoice_request_user_id BIGINT NULL;
