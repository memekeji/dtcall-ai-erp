# DTCall Commercial Readiness Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Complete and regression-test the nine approved commercial-readiness requirements across AI, approval, acquisition, BI, module management, and backup.

**Architecture:** Build on the existing Django services and models, adding explicit status machines, protected defaults, permission-filtered query services, and persistent background work. PostgreSQL with pgvector is the production RAG backend; SQLite keeps a bounded test fallback.

**Tech Stack:** Django 5.2, Django ORM, PostgreSQL/pgvector, SQLite fallback, Redis-compatible worker leases, Layui, ECharts, PyMuPDF/python-docx/openpyxl/python-pptx.

---

### Task 1: Unify AI task operations

**Files:**
- Modify: `apps/ai/models.py`
- Create: `apps/ai/services/task_center_service.py`
- Modify: `apps/ai/views.py`
- Modify: `apps/ai/urls.py`
- Modify: `templates/ai/workflow_execution_list.html`
- Modify: `templates/ai/workflow_execution_detail.html`
- Test: `apps/ai/tests_task_center.py`

1. Write failing tests for merged business/workflow task rows, user visibility, status filters, retry lineage, and cancellation state validation.
2. Run `python manage.py test apps.ai.tests_task_center -v 2` and confirm failures.
3. Add task lineage/cancellation metadata and a service that normalizes both task types.
4. Implement list/detail/action endpoints and replace placeholder operations.
5. Run the targeted tests and commit with `实现统一AI任务运营中心`.

### Task 2: Build the RAG persistence and ingestion pipeline

**Files:**
- Modify: `requirements.txt`
- Modify: `apps/ai/models.py`
- Create: `apps/ai/services/knowledge_ingestion.py`
- Create: `apps/ai/services/vector_backends.py`
- Create: `apps/ai/services/knowledge_permissions.py`
- Create: `apps/ai/management/commands/run_knowledge_worker.py`
- Create: `apps/ai/migrations/0011_knowledge_rag.py`
- Test: `apps/ai/tests_rag.py`

1. Write failing tests for structural parsing, deterministic chunks, deduplication, version replacement, permission scopes, retry state, and SQLite fallback limits.
2. Add document/version/chunk/index-job models and independent embedding settings.
3. Implement parsers, chunking, embedding batches, pgvector backend, and bounded SQLite fallback.
4. Implement lease-based indexing with cancellation, retries, and stale-job recovery.
5. Run tests and commit with `建立RAG知识库索引底座`.

### Task 3: Implement retrieval, citations, and assistant integration

**Files:**
- Replace: `apps/ai/services/rag_service.py`
- Modify: `apps/ai/services/enhanced_intent_service.py`
- Modify: `apps/ai/views.py`
- Modify: `templates/ai/chat.html`
- Modify: `templates/ai/knowledge_base_list.html`
- Modify: `templates/ai/knowledge_base_detail.html`
- Modify: `templates/ai/knowledge_item_form.html`
- Test: `apps/ai/tests_rag.py`

1. Write failing tests for hybrid retrieval, RRF ordering, permission-before-retrieval, citations, insufficient-evidence answers, and prompt-injection isolation.
2. Implement query rewrite, dense/keyword retrieval, fusion, optional reranking, grounded generation, and retrieval logging.
3. Route `KNOWLEDGE_BASE` and eligible general assistant queries through RAG and return structured citations.
4. Add indexing status, reindex, source visibility, and citation UI.
5. Run tests and commit with `接入全局助手RAG检索与引用`.

### Task 4: Add protected default approval flows

**Files:**
- Modify: `apps/approval/models.py`
- Create: `apps/approval/services/default_flows.py`
- Create: `apps/approval/services/business_approval.py`
- Modify: `apps/approval/views.py`
- Create: `apps/approval/migrations/0007_protected_default_flows.py`
- Create: `apps/approval/management/commands/ensure_default_flows.py`
- Test: `apps/approval/tests_default_flows.py`

1. Write failing tests for idempotent contract/purchase/reimbursement/report defaults, protected deletion, editable nodes, and role-based queues.
2. Add stable business keys and protection flags.
3. Implement initialization and unified approval instance/task queries.
4. Enforce deletion protection in UI, API, and service paths.
5. Run tests and commit with `建立受保护的默认业务审批流程`.

### Task 5: Connect contract, purchase, and reimbursement

**Files:**
- Modify: `apps/contract/models.py`
- Modify: `apps/contract/views.py`
- Modify: `apps/finance/models.py`
- Modify: `apps/finance/views.py`
- Modify: `templates/contract/sales_list.html`
- Modify: `templates/contract/purchase_list.html`
- Modify: `templates/finance/reimbursement/*.html`
- Test: `apps/contract/tests.py`
- Test: `apps/finance/tests.py`

1. Write failing submission, approval, rejection, CC, and list-scope tests.
2. Bind each business record to an approval instance and synchronize state transitions.
3. Replace placeholder tabs with approval-backed query scopes and actions.
4. Run targeted tests and commit with `接通合同采购报销审批闭环`.

### Task 6: Connect work reports and AI summaries

**Files:**
- Modify: `apps/personal/models.py`
- Modify: `apps/personal/forms.py`
- Modify: `apps/personal/views.py`
- Modify: `templates/personal/report/list.html`
- Modify: `templates/personal/report/form.html`
- Create: `apps/personal/services/report_summary.py`
- Test: `apps/personal/tests_report_workflow.py`

1. Write failing tests for submitters, reviewers, CC users, protected flow, and summary task records.
2. Add approval/CC and summary fields with migrations.
3. Implement submission and AI summary services with permission checks.
4. Update list/form UI and run tests.
5. Commit with `实现工作汇报审批抄送与AI总结`.

### Task 7: Close acquisition source-readiness gaps

**Files:**
- Modify: `apps/spider/services/orchestrator.py`
- Modify: `apps/spider/views.py`
- Modify: `templates/customer/spider_task_list.html`
- Modify: `templates/customer/spider_task_detail.html`
- Modify: `apps/spider/management/commands/check_acquisition_readiness.py`
- Test: `apps/spider/tests.py`

1. Reproduce the reported zero-result/failed-source run in a deterministic connector test.
2. Add startup readiness snapshots, source outcome classification, fallback suggestions, and accurate terminal status.
3. Verify qualified profiles import into the public pool exactly once.
4. Run worker integration tests and commit with `完善公开来源采集运行闭环`.

### Task 8: Rebuild the four BI dashboards

**Files:**
- Modify: `apps/home/dashboard_views.py`
- Modify: `templates/home/dashboard.html`
- Modify: `templates/home/finance_dashboard.html`
- Modify: `templates/home/business_dashboard.html`
- Modify: `templates/home/production_dashboard.html`
- Test: `apps/home/tests_dashboard.py`

1. Write failing tests for real aggregates, date/organization filters, empty data, and data-scope enforcement.
2. Extract common metric payloads and remove synthetic targets.
3. Build a shared responsive BI shell with stable chart dimensions and drill-down links.
4. Run tests and browser screenshot checks at desktop/mobile widths.
5. Commit with `重构四套现代化BI数据大屏`.

### Task 9: Implement protected module toggles

**Files:**
- Modify: `apps/system/models.py`
- Create: `apps/system/services/module_service.py`
- Modify: `apps/system/views.py`
- Modify: `apps/system/decorators/module_check.py`
- Modify: `templates/module/list.html`
- Test: `apps/system/tests_modules.py`

1. Write failing tests for protected modules, dependency conflicts, menu suppression, route guards, and audit logs.
2. Implement the toggle service and endpoint.
3. Redesign cards with real switches and visible dependency reasons.
4. Run tests and commit with `实现受依赖保护的模块开关`.

### Task 10: Repair backup execution and recovery verification

**Files:**
- Modify: `apps/system/models.py`
- Create: `apps/system/services/backup_service.py`
- Modify: `apps/system/views.py`
- Modify: `apps/system/management/commands/auto_backup.py`
- Modify: `apps/system/management/commands/create_backup.py`
- Modify: `templates/backup/list.html`
- Modify: `templates/backup/policy_list.html`
- Test: `apps/system/tests_backup.py`

1. Write failing tests for due-policy calculation, duplicate prevention, atomic publication, SHA-256 checks, retention, failed records, and restore drills.
2. Implement database-aware backup adapters and persisted execution states.
3. Add verify/download/drill actions and admin-only destructive restore confirmation.
4. Run tests and commit with `修复自动备份校验与恢复演练`.

### Task 11: Full regression and release checks

**Files:**
- Modify: `.env.example`
- Modify: `README.md`
- Create: `docs/release/commercial-readiness-checklist.md`

1. Run `python manage.py check` and `python manage.py makemigrations --check --dry-run`.
2. Run affected application test suites, then the complete Django suite.
3. Run PostgreSQL migration/pgvector smoke checks and SQLite fallback tests.
4. Run browser regression for all changed workflows and verify responsive layouts.
5. Document required workers, pgvector setup, health checks, backup drill, and rollback procedure.
6. Commit with `完成商业化功能全量回归与上线检查`.
