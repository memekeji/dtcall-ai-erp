ALTER TABLE spider_enterprise_profile
  ADD COLUMN customer_id BIGINT UNSIGNED NULL AFTER id,
  ADD UNIQUE KEY uq_spider_profile_customer (customer_id),
  ADD CONSTRAINT fk_spider_profile_customer
    FOREIGN KEY (customer_id) REFERENCES mimu_customer(id) ON DELETE SET NULL;
