CREATE TABLE IF NOT EXISTS supply_chain_demand_forecast_plan (
 id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT, name VARCHAR(100) NOT NULL, code VARCHAR(50) NOT NULL, product_id BIGINT UNSIGNED NULL,
 period_start DATE NOT NULL, period_end DATE NOT NULL, version VARCHAR(20) NOT NULL DEFAULT '1.0', status VARCHAR(20) NOT NULL DEFAULT 'draft', summary TEXT NOT NULL,
 source_type VARCHAR(50) NOT NULL DEFAULT '', source_id BIGINT UNSIGNED NULL, source_code VARCHAR(100) NOT NULL DEFAULT '', source_snapshot JSON NOT NULL,
 created_by_id BIGINT UNSIGNED NULL, create_time DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6), update_time DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
 PRIMARY KEY(id), UNIQUE KEY uk_supply_forecast_code(code), UNIQUE KEY uk_supply_forecast_source(source_type,source_id), KEY idx_supply_forecast_status(status), KEY idx_supply_forecast_product_period(product_id,period_start,period_end),
 CONSTRAINT fk_supply_forecast_product FOREIGN KEY(product_id) REFERENCES inventory_item(id) ON DELETE SET NULL, CONSTRAINT fk_supply_forecast_creator FOREIGN KEY(created_by_id) REFERENCES mimu_admin(id) ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
CREATE TABLE IF NOT EXISTS supply_chain_demand_forecast_snapshot (
 id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT, forecast_plan_id BIGINT UNSIGNED NOT NULL, product_id BIGINT UNSIGNED NULL, shipped_quantity DECIMAL(14,2) NOT NULL DEFAULT 0, inventory_quantity DECIMAL(14,2) NOT NULL DEFAULT 0, wip_quantity DECIMAL(14,2) NOT NULL DEFAULT 0, inbound_quantity DECIMAL(14,2) NOT NULL DEFAULT 0, prepared_quantity DECIMAL(14,2) NOT NULL DEFAULT 0, manual_adjustment DECIMAL(14,2) NOT NULL DEFAULT 0, notes TEXT NOT NULL, create_time DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
 PRIMARY KEY(id), KEY idx_supply_snapshot_plan(forecast_plan_id,create_time), CONSTRAINT fk_supply_snapshot_plan FOREIGN KEY(forecast_plan_id) REFERENCES supply_chain_demand_forecast_plan(id) ON DELETE CASCADE, CONSTRAINT fk_supply_snapshot_product FOREIGN KEY(product_id) REFERENCES inventory_item(id) ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
CREATE TABLE IF NOT EXISTS supply_chain_demand_forecast_result (
 id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT, forecast_plan_id BIGINT UNSIGNED NOT NULL, predicted_quantity DECIMAL(14,2) NOT NULL DEFAULT 0, safety_stock DECIMAL(14,2) NOT NULL DEFAULT 0, recommended_quantity DECIMAL(14,2) NOT NULL DEFAULT 0, confidence DECIMAL(5,2) NOT NULL DEFAULT 0, risk_level VARCHAR(20) NOT NULL DEFAULT 'unknown', summary TEXT NOT NULL, create_time DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
 PRIMARY KEY(id), KEY idx_supply_result_plan(forecast_plan_id,create_time), CONSTRAINT fk_supply_result_plan FOREIGN KEY(forecast_plan_id) REFERENCES supply_chain_demand_forecast_plan(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
CREATE TABLE IF NOT EXISTS supply_chain_material_preparation_review (
 id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT, forecast_result_id BIGINT UNSIGNED NOT NULL, code VARCHAR(50) NOT NULL, status VARCHAR(20) NOT NULL DEFAULT 'pending', comment TEXT NOT NULL, reviewer_id BIGINT UNSIGNED NULL, create_time DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6), update_time DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
 PRIMARY KEY(id), UNIQUE KEY uk_supply_preparation_review_code(code), KEY idx_supply_preparation_review_status(status), CONSTRAINT fk_supply_preparation_result FOREIGN KEY(forecast_result_id) REFERENCES supply_chain_demand_forecast_result(id) ON DELETE CASCADE, CONSTRAINT fk_supply_preparation_reviewer FOREIGN KEY(reviewer_id) REFERENCES mimu_admin(id) ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
