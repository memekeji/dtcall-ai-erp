CREATE TABLE IF NOT EXISTS crm_opportunity (
 id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT, name VARCHAR(255) NOT NULL, customer_id BIGINT NOT NULL, pipeline_id BIGINT NOT NULL DEFAULT 0,
 stage_code VARCHAR(64) NOT NULL DEFAULT 'qualification', amount DECIMAL(15,2) NOT NULL DEFAULT 0.00, expected_close_date DATE NULL,
 version BIGINT NOT NULL DEFAULT 1, create_time DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6), update_time DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
 PRIMARY KEY(id), KEY idx_crm_opportunity_customer(customer_id), KEY idx_crm_opportunity_stage(stage_code)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
CREATE TABLE IF NOT EXISTS crm_quote (
 id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT, number VARCHAR(64) NOT NULL, title VARCHAR(255) NOT NULL DEFAULT '', opportunity_id BIGINT NOT NULL, customer_id BIGINT NOT NULL,
 status VARCHAR(32) NOT NULL DEFAULT 'draft', total_amount DECIMAL(15,2) NOT NULL DEFAULT 0.00, valid_until DATE NULL, reject_reason VARCHAR(500) NOT NULL DEFAULT '', version BIGINT NOT NULL DEFAULT 1,
 converted_order_id BIGINT NOT NULL DEFAULT 0, converted_contract_id BIGINT NOT NULL DEFAULT 0, create_time DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6), update_time DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
 PRIMARY KEY(id), UNIQUE KEY uk_crm_quote_number(number), KEY idx_crm_quote_opportunity(opportunity_id), KEY idx_crm_quote_status(status)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
CREATE TABLE IF NOT EXISTS crm_quote_line (
 id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT, quote_id BIGINT NOT NULL, product_name VARCHAR(255) NOT NULL, specification VARCHAR(255) NOT NULL DEFAULT '', quantity DECIMAL(15,4) NOT NULL,
 unit_price DECIMAL(15,4) NOT NULL, discount_rate DECIMAL(8,4) NOT NULL DEFAULT 1.0000, amount DECIMAL(15,2) NOT NULL, create_time DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
 PRIMARY KEY(id), KEY idx_crm_quote_line_quote(quote_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
CREATE TABLE IF NOT EXISTS crm_quote_order (
 id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT, quote_id BIGINT NOT NULL, order_number VARCHAR(64) NOT NULL, customer_id BIGINT NOT NULL, amount DECIMAL(15,2) NOT NULL,
 create_time DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6), PRIMARY KEY(id), UNIQUE KEY uk_crm_quote_order_quote(quote_id), UNIQUE KEY uk_crm_quote_order_number(order_number)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
CREATE TABLE IF NOT EXISTS crm_quote_contract (
 id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT, quote_id BIGINT NOT NULL, contract_number VARCHAR(64) NOT NULL, customer_id BIGINT NOT NULL, amount DECIMAL(15,2) NOT NULL,
 create_time DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6), PRIMARY KEY(id), UNIQUE KEY uk_crm_quote_contract_quote(quote_id), UNIQUE KEY uk_crm_quote_contract_number(contract_number)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
