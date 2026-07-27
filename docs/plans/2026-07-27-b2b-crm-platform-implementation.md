# B2B Enterprise CRM Platform Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Upgrade the existing customer module into a complete privately deployed B2B CRM covering leads, opportunities, activities, quotes, automation, forecasting, AI assistance, integrations, migration, and regression testing.

**Architecture:** Keep `customer.Customer` as the enterprise account master and create an independent `apps/crm` Django application for leads, opportunities, activities, quotes, automation, forecasting, and CRM pages. Connect cross-module behavior through a PostgreSQL transactional outbox, process it with Redis/Celery workers, keep legacy customer URLs as compatibility entry points, and use the existing Layui interaction patterns.

**Tech Stack:** Django 5.2, Django ORM, Django REST Framework where already used, Layui templates, PostgreSQL 14+ for production, SQLite for fast tests, Redis, Celery/Beat, ASGI/Channels, and Django `TestCase`.

---

## Execution Amendments

Repository review after the plan was approved found deployment and ownership constraints that supersede some paths below:

- New CRM domain files live under `apps/crm/`, not `apps/customer/crm_models.py` or `apps/customer/crm/`.
- New CRM tests live under `apps/crm/tests/`; add package initializers so Django discovery is stable on Windows.
- `apps/customer` changes are limited to permission hardening, customer 360 integration, legacy URL compatibility, and historical data adapters.
- PostgreSQL is the only supported production database. MySQL compatibility is not a release requirement; SQLite remains a test backend.
- Task 0 below is mandatory before Task 1 because the current CI and container entrypoint do not reliably run tests, migrations, ASGI, or sidecars.

### Task 0: Test and private-deployment baseline

**Files:**
- Modify: `.github/workflows/ci.yml`
- Create: `.dockerignore`
- Modify: `Dockerfile`
- Modify: `docker-entrypoint.sh`
- Modify: `docker-compose.yml`
- Modify: `requirements.txt`
- Create: `dtcall/celery.py`
- Modify: `dtcall/__init__.py`
- Modify: `dtcall/tests.py`

**Step 1: Write failing infrastructure tests**

Add static contract tests proving that CI runs real Django checks/tests, the entrypoint executes supplied commands, migration failures stop startup, ASGI is used for WebSocket-capable deployment, Compose has separate migration/web/worker/beat services with health dependencies, sensitive paths are excluded from Docker context, and required runtime packages are pinned.

**Step 2: Verify RED**

Run: `python manage.py test dtcall.tests -v 2`

Expected: the new deployment contract tests FAIL against the current files.

**Step 3: Implement the production baseline**

Use a command-aware entrypoint, fail-fast migration job, ASGI server, Celery application, Redis-backed worker/beat services, PostgreSQL client tools, health checks, and a restrictive `.dockerignore`. Do not auto-run migrations from every Web or Worker container.

**Step 4: Verify GREEN**

Run: `python manage.py test dtcall.tests -v 2`

Run: `python manage.py check`

Expected: infrastructure contract tests PASS and Django reports no issues.

**Step 5: Commit**

Run: `git add .github/workflows/ci.yml .dockerignore Dockerfile docker-entrypoint.sh docker-compose.yml requirements.txt dtcall/celery.py dtcall/__init__.py dtcall/tests.py`

Run: `git commit -m "加固CRM测试与私有化运行底座"`

### Path mapping for Tasks 1-15

- `apps/customer/crm_models.py` -> `apps/crm/models.py`
- `apps/customer/crm/` -> `apps/crm/services/`
- `apps/customer/crm_forms.py` -> `apps/crm/forms.py`
- `apps/customer/crm_views.py` -> `apps/crm/views.py`
- CRM-owned additions in `apps/customer/urls.py` -> `apps/crm/urls.py`, with compatibility redirects kept in customer URLs
- `templates/customer/crm/` -> `templates/crm/`
- `apps/customer/tests_crm_*.py` -> corresponding modules under `apps/crm/tests/`
- CRM management commands -> `apps/crm/management/commands/`


### Task 1: CRM domain model foundation

**Files:**
- Create: `apps/customer/crm_models.py`
- Modify: `apps/customer/models.py`
- Create: `apps/customer/migrations/0010_b2b_crm_core.py`
- Create: `apps/customer/tests_crm_models.py`

**Step 1: Write failing model tests**

Cover `Lead`, `SalesPipeline`, `OpportunityStage`, `Opportunity`, `OpportunityStageHistory`, `OpportunityProduct`, `Competitor`, `OpportunityCompetitor`, `CustomerTeamMember`, `SalesActivity`, `SalesTask`, `Quote`, `QuoteLine`, `QuoteVersion`, `CRMEvent`, `AutomationRule`, `AutomationExecution`, `ForecastSnapshot`, `CRMModelVersion`, and `CRMAuditLog`.

Assert unique constraints, amount validation, stage ordering, terminal stage flags, quote totals, event idempotency, and soft-delete/default ordering behavior.

**Step 2: Verify RED**

Run: `python manage.py test apps.customer.tests_crm_models -v 2`

Expected: FAIL because the CRM models do not exist.

**Step 3: Implement the models and migration**

Use `settings.AUTH_USER_MODEL`, string references to existing customer models, decimal fields for money, JSON fields only for versioned structured payloads, explicit indexes on status/owner/date/stage, and database constraints for probability and non-negative monetary values.

Import the new model classes at the bottom of `apps/customer/models.py` so Django registers them under the `customer` app without moving legacy models.

**Step 4: Verify GREEN and migration integrity**

Run: `python manage.py test apps.customer.tests_crm_models -v 2`

Run: `python manage.py makemigrations --check --dry-run`

Expected: model tests PASS and no missing migrations.

**Step 5: Commit**

Run: `git add apps/customer/crm_models.py apps/customer/models.py apps/customer/migrations/0010_b2b_crm_core.py apps/customer/tests_crm_models.py`

Run: `git commit -m "新增CRM核心领域模型"`

### Task 2: Unified CRM data permissions

**Files:**
- Create: `apps/customer/crm/permissions.py`
- Create: `apps/customer/crm/__init__.py`
- Modify: `apps/customer/views.py`
- Modify: `apps/customer/api_views.py`
- Modify: `apps/customer/ai_views.py`
- Create: `apps/customer/tests_crm_permissions.py`

**Step 1: Write failing permission tests**

Cover owner, customer-team member, department scope, administrator scope, unrelated user denial, exact migration of `share_ids`, and consistent visibility across HTML detail, JSON APIs, AI classification/profile endpoints, exports, and batch actions.

Include a regression test proving user ID `1` does not match legacy shared user ID `11`.

**Step 2: Verify RED**

Run: `python manage.py test apps.customer.tests_crm_permissions -v 2`

Expected: FAIL on direct object fetches and substring sharing.

**Step 3: Implement permission selectors**

Provide `customer_scope(user)`, `lead_scope(user)`, `opportunity_scope(user)`, `can_access_customer(user, customer)`, and exact legacy share parsing. Replace direct `Customer.objects.get(...)` access in customer APIs and AI APIs with scoped retrieval.

**Step 4: Verify GREEN**

Run: `python manage.py test apps.customer.tests_crm_permissions apps.customer.tests -v 1`

Expected: permission tests and legacy customer tests PASS.

**Step 5: Commit**

Run: `git commit -am "统一CRM数据权限校验"`

### Task 3: Lead lifecycle and conversion service

**Files:**
- Create: `apps/customer/crm/services.py`
- Create: `apps/customer/crm/selectors.py`
- Create: `apps/customer/tests_crm_leads.py`
- Modify: `apps/customer/crm_models.py`
- Create: `apps/customer/migrations/0011_crm_lead_conversion.py`

**Step 1: Write failing lifecycle tests**

Test normalization, duplicate matching, assignment, SLA timestamps, invalidation, idempotent conversion, reuse of an existing customer/contact, optional initial opportunity creation, audit records, and rollback when any conversion step fails.

**Step 2: Verify RED**

Run: `python manage.py test apps.customer.tests_crm_leads -v 2`

Expected: FAIL because lead services are missing.

**Step 3: Implement transactional services**

Add `normalize_lead`, `find_lead_duplicates`, `assign_lead`, `change_lead_status`, and `convert_lead`. Use `transaction.atomic`, `select_for_update`, explicit result objects, and persisted conversion records.

**Step 4: Verify GREEN**

Run: `python manage.py test apps.customer.tests_crm_leads -v 2`

Expected: PASS.

**Step 5: Commit**

Run: `git add apps/customer/crm apps/customer/crm_models.py apps/customer/migrations/0011_crm_lead_conversion.py apps/customer/tests_crm_leads.py`

Run: `git commit -m "实现销售线索生命周期与转化"`

### Task 4: Opportunity pipeline and stage transition service

**Files:**
- Modify: `apps/customer/crm/services.py`
- Create: `apps/customer/tests_crm_opportunities.py`

**Step 1: Write failing opportunity tests**

Test default pipeline creation, stage entry requirements, stage history, duration calculation, probability changes, expected-date movement, product totals, won/lost requirements, competitor capture, optimistic concurrency, and event emission.

**Step 2: Verify RED**

Run: `python manage.py test apps.customer.tests_crm_opportunities -v 2`

Expected: FAIL because stage transition services are absent.

**Step 3: Implement opportunity services**

Add `create_opportunity`, `transition_opportunity`, `mark_opportunity_won`, `mark_opportunity_lost`, `recalculate_opportunity_amount`, and `opportunity_risk_signals`. All transitions must lock the opportunity row and append immutable history.

**Step 4: Verify GREEN**

Run: `python manage.py test apps.customer.tests_crm_opportunities -v 2`

Expected: PASS.

**Step 5: Commit**

Run: `git commit -am "实现商机管道与阶段历史"`

### Task 5: CRM events, automation, and audit execution

**Files:**
- Create: `apps/customer/crm/events.py`
- Create: `apps/customer/crm/automation.py`
- Create: `apps/customer/management/commands/process_crm_events.py`
- Create: `apps/customer/tests_crm_automation.py`
- Modify: `apps/customer/crm/services.py`

**Step 1: Write failing automation tests**

Test event idempotency, condition groups, field comparisons, delayed actions, task creation, field update, assignment, notification adapter calls, retries, permanent failures, dry-run, replay, loop protection, and immutable published rule versions.

**Step 2: Verify RED**

Run: `python manage.py test apps.customer.tests_crm_automation -v 2`

Expected: FAIL because the event dispatcher and automation executor are missing.

**Step 3: Implement the executor**

Persist events inside business transactions, claim pending events with row locks, execute whitelisted actions, record every attempt, and never evaluate arbitrary Python. The management command must support `--once`, `--limit`, `--retry-failed`, and `--dry-run`.

**Step 4: Verify GREEN**

Run: `python manage.py test apps.customer.tests_crm_automation -v 2`

Expected: PASS.

**Step 5: Commit**

Run: `git add apps/customer/crm apps/customer/management/commands/process_crm_events.py apps/customer/tests_crm_automation.py`

Run: `git commit -m "新增CRM事件与自动化执行引擎"`

### Task 6: Lead center UI and APIs

**Files:**
- Create: `apps/customer/crm_forms.py`
- Create: `apps/customer/crm_views.py`
- Modify: `apps/customer/urls.py`
- Create: `templates/customer/crm/lead_list.html`
- Create: `templates/customer/crm/lead_form.html`
- Create: `templates/customer/crm/lead_detail.html`
- Create: `templates/customer/crm/lead_convert.html`
- Create: `apps/customer/tests_crm_lead_views.py`

**Step 1: Write failing view tests**

Test scoped list data, filters, create/edit, duplicate preview, assignment, invalidation, conversion, validation errors, CSRF, JSON error shape, and mobile-safe template markers.

**Step 2: Verify RED**

Run: `python manage.py test apps.customer.tests_crm_lead_views -v 2`

Expected: FAIL because routes and templates do not exist.

**Step 3: Implement views and templates**

Follow existing Layui list/form patterns. Keep commands in icon or concise action buttons, provide table/list density suitable for repeated sales work, and return per-row failures for batch actions.

**Step 4: Verify GREEN**

Run: `python manage.py test apps.customer.tests_crm_lead_views -v 2`

Expected: PASS.

**Step 5: Commit**

Run: `git add apps/customer/crm_forms.py apps/customer/crm_views.py apps/customer/urls.py templates/customer/crm apps/customer/tests_crm_lead_views.py`

Run: `git commit -m "新增销售线索中心"`

### Task 7: Opportunity pipeline, workbench, and customer 360 UI

**Files:**
- Modify: `apps/customer/crm_views.py`
- Modify: `apps/customer/urls.py`
- Modify: `apps/customer/views.py`
- Modify: `templates/customer/customer_detail.html`
- Replace: `templates/customer/opportunity_list.html`
- Create: `templates/customer/crm/workbench.html`
- Create: `templates/customer/crm/opportunity_detail.html`
- Create: `templates/customer/crm/activity_task_center.html`
- Create: `apps/customer/tests_crm_opportunity_views.py`

**Step 1: Write failing workflow tests**

Test workbench metrics, pipeline filters, Kanban stage payload, stage move validation, opportunity detail timeline, activity/task create-complete flows, customer 360 aggregation, and legacy opportunity URL compatibility.

**Step 2: Verify RED**

Run: `python manage.py test apps.customer.tests_crm_opportunity_views -v 2`

Expected: FAIL against the current customer-intent opportunity page.

**Step 3: Implement the workflow UI**

Serve Kanban and table modes from the same scoped selector. Move stages through the domain service, not direct updates. Add customer 360 tabs for opportunities, quotes, tasks, activity timeline, revenue, risk, and renewals without removing existing enterprise profile sections.

**Step 4: Verify GREEN**

Run: `python manage.py test apps.customer.tests_crm_opportunity_views apps.customer.tests -v 1`

Expected: PASS.

**Step 5: Commit**

Run: `git commit -am "升级商机管道与客户全景工作台"`

### Task 8: Quote versioning, approvals, and revenue conversion

**Files:**
- Modify: `apps/customer/crm/services.py`
- Modify: `apps/customer/crm_forms.py`
- Modify: `apps/customer/crm_views.py`
- Modify: `apps/customer/urls.py`
- Create: `templates/customer/crm/quote_list.html`
- Create: `templates/customer/crm/quote_form.html`
- Create: `templates/customer/crm/quote_detail.html`
- Create: `apps/customer/tests_crm_quotes.py`

**Step 1: Write failing quote tests**

Test line totals, tax, discount and margin boundaries, immutable versions, approval requirements, rejection, customer acceptance, idempotent conversion to existing `CustomerContract`/`CustomerOrder`, and audit history.

**Step 2: Verify RED**

Run: `python manage.py test apps.customer.tests_crm_quotes -v 2`

Expected: FAIL because quote services and pages are absent.

**Step 3: Implement quote workflows**

Reuse the project approval module where its generic approval contract fits; otherwise keep a CRM approval record linked to quote versions. Conversion must call existing contract/order creation services or equivalent validated model workflows.

**Step 4: Verify GREEN**

Run: `python manage.py test apps.customer.tests_crm_quotes apps.contract apps.finance -v 1`

Expected: PASS.

**Step 5: Commit**

Run: `git commit -am "新增报价审批与收入转化闭环"`

### Task 9: Analytics, forecasting snapshots, and backtesting

**Files:**
- Create: `apps/customer/crm/analytics.py`
- Create: `apps/customer/crm/forecasting.py`
- Create: `apps/customer/management/commands/snapshot_crm_forecast.py`
- Create: `apps/customer/management/commands/backtest_crm_forecast.py`
- Create: `apps/customer/tests_crm_analytics.py`

**Step 1: Write failing analytics tests**

Use a fixed historical fixture to test lead conversion, funnel movement, stage duration, win rate, weighted pipeline, forecast categories, snapshot immutability, forecast error, Brier score, calibration buckets, date error, leakage prevention, and rule-model fallback.

**Step 2: Verify RED**

Run: `python manage.py test apps.customer.tests_crm_analytics -v 2`

Expected: FAIL because analytics and backtesting functions are missing.

**Step 3: Implement fact queries and baseline prediction**

Build reports from stage history and snapshots. Implement a deterministic explainable baseline using stage probability plus tested risk adjustments. Store model versions and backtest metrics; activate a learned or AI model only when it beats the configured baseline.

**Step 4: Verify GREEN**

Run: `python manage.py test apps.customer.tests_crm_analytics -v 2`

Expected: PASS with exact fixture metrics.

**Step 5: Commit**

Run: `git add apps/customer/crm apps/customer/management/commands/snapshot_crm_forecast.py apps/customer/management/commands/backtest_crm_forecast.py apps/customer/tests_crm_analytics.py`

Run: `git commit -m "新增销售分析预测与历史回测"`

### Task 10: CRM dashboards and drill-down reports

**Files:**
- Modify: `apps/customer/crm_views.py`
- Modify: `apps/customer/urls.py`
- Create: `templates/customer/crm/dashboard.html`
- Create: `templates/customer/crm/forecast.html`
- Create: `apps/customer/tests_crm_dashboard_views.py`

**Step 1: Write failing dashboard tests**

Test role-scoped totals, funnel consistency, forecast category totals, date filters, team filters, empty states, metric drill-down links, and response-query bounds.

**Step 2: Verify RED**

Run: `python manage.py test apps.customer.tests_crm_dashboard_views -v 2`

Expected: FAIL because dashboard routes are missing.

**Step 3: Implement dashboards**

Provide sales workbench, manager dashboard, and forecast submission/review. Every metric endpoint returns both value and drill-down filter metadata.

**Step 4: Verify GREEN**

Run: `python manage.py test apps.customer.tests_crm_dashboard_views -v 2`

Expected: PASS.

**Step 5: Commit**

Run: `git commit -am "新增CRM销售驾驶舱与预测看板"`

### Task 11: Explainable AI assistance and natural-language CRM queries

**Files:**
- Create: `apps/customer/crm/intelligence.py`
- Modify: `apps/customer/ai_views.py`
- Modify: `apps/ai/services/module_adapters/customer.py`
- Create: `apps/customer/tests_crm_intelligence.py`

**Step 1: Write failing intelligence tests**

Test evidence-linked extraction, fact/inference/unknown separation, next-best-action fallback, risk explanations, permission-scoped natural-language query plans, field whitelist, row limit, no arbitrary SQL, malformed model output, and AI-unavailable degradation.

Add regressions for `FollowRecord.content` and the serializer field-name mismatch discovered in the existing CRM audit.

**Step 2: Verify RED**

Run: `python manage.py test apps.customer.tests_crm_intelligence -v 2`

Expected: FAIL on missing intelligence services and existing field mismatches.

**Step 3: Implement guarded intelligence services**

Use existing AI provider configuration. Validate structured responses, attach evidence and timestamps, persist model/version metadata, and execute only whitelisted selector plans under the unified permission scope.

**Step 4: Verify GREEN**

Run: `python manage.py test apps.customer.tests_crm_intelligence apps.ai.tests -v 1`

Expected: PASS.

**Step 5: Commit**

Run: `git commit -am "增强CRM可解释智能与自然语言分析"`

### Task 12: Channel adapters and private deployment readiness

**Files:**
- Create: `apps/customer/crm/channels.py`
- Create: `apps/customer/crm/channel_registry.py`
- Create: `apps/customer/tests_crm_channels.py`
- Modify: `apps/customer/views.py`
- Modify: `templates/customer/ai_robot.html`

**Step 1: Write failing adapter tests**

Test SMTP, generic signed HTTP for SMS/WeCom, SIP submission, calendar/Webhook contracts, credential masking, health states, timeout classification, provider IDs, callback signatures, retries, suppression, and refusal to report success without provider evidence.

**Step 2: Verify RED**

Run: `python manage.py test apps.customer.tests_crm_channels -v 2`

Expected: FAIL because unified channel adapters are absent.

**Step 3: Implement adapters**

Reuse existing system-page configuration patterns. Keep credentials encrypted or delegated to the existing secure configuration store, return masked values, and expose `disabled`, `degraded`, `ready`, and `blocked` readiness states.

**Step 4: Verify GREEN**

Run: `python manage.py test apps.customer.tests_crm_channels -v 2`

Expected: PASS with local fake-provider fixtures.

**Step 5: Commit**

Run: `git add apps/customer/crm apps/customer/tests_crm_channels.py apps/customer/views.py templates/customer/ai_robot.html`

Run: `git commit -m "完善CRM全渠道适配与就绪检查"`

### Task 13: Menus, permissions, migration, and operational commands

**Files:**
- Modify: `apps/system/menu_config.py`
- Modify: `apps/system/context_processors.py`
- Modify: `apps/system/tests.py`
- Create: `apps/customer/management/commands/backfill_b2b_crm.py`
- Create: `apps/customer/tests_crm_migration.py`
- Create: `docs/deployment/b2b-crm-private-deployment.md`

**Step 1: Write failing integration tests**

Test menu visibility and permission codes for workbench, leads, opportunities, tasks, quotes, dashboards, automation, and settings. Test dry-run/idempotent backfill of legacy high-intent customers, exact `share_ids` team conversion, default pipeline creation, anomaly reporting, and record-count reconciliation.

**Step 2: Verify RED**

Run: `python manage.py test apps.customer.tests_crm_migration apps.system.tests -v 2`

Expected: FAIL because menus, permissions, and migration command are absent.

**Step 3: Implement operational integration**

Add stable menu IDs and permission mappings. The backfill command must support `--dry-run`, `--batch-size`, `--customer-id`, and `--report`. Document event worker, forecast snapshot schedule, channel readiness, rollback, backup, and post-migration reconciliation.

**Step 4: Verify GREEN**

Run: `python manage.py test apps.customer.tests_crm_migration apps.system.tests -v 1`

Expected: PASS.

**Step 5: Commit**

Run: `git add apps/system apps/customer/management/commands/backfill_b2b_crm.py apps/customer/tests_crm_migration.py docs/deployment/b2b-crm-private-deployment.md`

Run: `git commit -m "接入CRM菜单权限与历史数据迁移"`

### Task 14: Full regression, browser verification, and production hardening

**Files:**
- Modify: CRM files only when a regression test proves a defect
- Create: `apps/customer/tests_crm_performance.py`
- Create: `docs/plans/2026-07-27-b2b-crm-regression-report.md`

**Step 1: Run static and migration checks**

Run: `python manage.py check`

Run: `python manage.py makemigrations --check --dry-run`

Run: `python manage.py migrate --plan`

Expected: no system errors and no missing migrations.

**Step 2: Run focused regression**

Run: `python manage.py test apps.customer apps.contract apps.finance apps.ai apps.system -v 1`

Expected: PASS.

**Step 3: Run the full suite**

Run: `python manage.py test -v 1`

Expected: PASS with zero failures and zero errors.

**Step 4: Run performance and security checks**

Verify bounded query counts for lead list, opportunity Kanban, customer 360, dashboard, and bulk actions. Verify unauthorized object IDs, CSV exports, AI tools, callbacks, and automation actions cannot bypass scope.

Run: `python manage.py test apps.customer.tests_crm_performance apps.customer.tests_crm_permissions -v 2`

Expected: PASS.

**Step 5: Run browser regression**

Start the local server and use Playwright on desktop and mobile viewports. Cover login, workbench, lead create/convert, opportunity stage move, quote approval, customer 360, dashboard drill-down, automation dry-run, and permission denial. Capture screenshots and check layout overlap, console errors, failed requests, and nonblank charts.

**Step 6: Run historical backtest**

Run: `python manage.py backtest_crm_forecast --report docs/plans/2026-07-27-b2b-crm-backtest.json`

Expected: report includes sample counts, baseline and candidate metrics, leakage checks, segment metrics, and activation decision. A candidate that does not beat baseline remains inactive.

**Step 7: Write the regression report and commit**

Record exact commands, test counts, failures fixed, browser viewports, migration reconciliation, query counts, backtest metrics, known external-credential limitations, and release/rollback steps.

Run: `git add apps/customer docs/plans/2026-07-27-b2b-crm-regression-report.md docs/plans/2026-07-27-b2b-crm-backtest.json`

Run: `git commit -m "完成B2B CRM全量回归与生产加固"`

### Task 15: Final acceptance audit

**Files:**
- Modify only files associated with defects proven during acceptance

**Step 1: Reconcile requirements**

Check every item in `docs/plans/2026-07-27-b2b-crm-platform-design.md` against implemented code, automated tests, browser evidence, migration reports, and backtest results.

**Step 2: Re-run final proof commands**

Run: `python manage.py check`

Run: `python manage.py makemigrations --check --dry-run`

Run: `python manage.py test -v 1`

Run: `git status --short`

Expected: checks and tests PASS; only intentionally ignored/unrelated user files remain untracked.

**Step 3: Commit any acceptance fixes**

For each discovered defect, add a failing regression test, verify RED, implement the minimal fix, verify GREEN, and create a Chinese commit describing the correction.
