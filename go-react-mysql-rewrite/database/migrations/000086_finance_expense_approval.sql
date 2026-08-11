ALTER TABLE basedata_approval_flow
  ADD COLUMN IF NOT EXISTS business_key VARCHAR(50) NULL,
  ADD UNIQUE KEY IF NOT EXISTS uk_approval_flow_business_key (business_key);

ALTER TABLE finance_expense
  ADD COLUMN IF NOT EXISTS approval_id BIGINT UNSIGNED NULL,
  ADD COLUMN IF NOT EXISTS check_flow_id BIGINT UNSIGNED NOT NULL DEFAULT 0,
  ADD COLUMN IF NOT EXISTS check_step_sort INT NOT NULL DEFAULT 0,
  ADD COLUMN IF NOT EXISTS check_uids VARCHAR(500) NOT NULL DEFAULT '',
  ADD COLUMN IF NOT EXISTS check_last_uid VARCHAR(500) NOT NULL DEFAULT '',
  ADD COLUMN IF NOT EXISTS check_history_uids VARCHAR(500) NOT NULL DEFAULT '',
  ADD COLUMN IF NOT EXISTS check_copy_uids VARCHAR(500) NOT NULL DEFAULT '',
  ADD COLUMN IF NOT EXISTS check_time BIGINT UNSIGNED NOT NULL DEFAULT 0,
  ADD KEY IF NOT EXISTS idx_finance_expense_approval (approval_id),
  ADD CONSTRAINT fk_finance_expense_approval FOREIGN KEY (approval_id) REFERENCES oa_approval_request (id) ON DELETE SET NULL;

INSERT INTO basedata_approval_flow (name,code,description,is_active,form_fields,business_key,created_at)
SELECT '费用报销审批流程','DEFAULT_REIMBURSEMENT','系统初始化的费用报销审批流程，请在流程设计器配置审批人。',1,'[]','reimbursement',NOW(6)
WHERE NOT EXISTS (SELECT 1 FROM basedata_approval_flow WHERE business_key='reimbursement' OR code='DEFAULT_REIMBURSEMENT');
