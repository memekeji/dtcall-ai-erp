ALTER TABLE production_material_issue
  ADD COLUMN material_request_id BIGINT UNSIGNED NULL,
  ADD KEY idx_production_material_issue_request (material_request_id),
  ADD CONSTRAINT fk_production_material_issue_request FOREIGN KEY (material_request_id) REFERENCES production_material_request(id) ON DELETE SET NULL;

ALTER TABLE production_material_issue_item
  ADD COLUMN material_request_item_id BIGINT UNSIGNED NULL,
  ADD KEY idx_production_material_issue_item_request_item (material_request_item_id),
  ADD CONSTRAINT fk_production_material_issue_item_request_item FOREIGN KEY (material_request_item_id) REFERENCES production_material_request_item(id) ON DELETE SET NULL;
