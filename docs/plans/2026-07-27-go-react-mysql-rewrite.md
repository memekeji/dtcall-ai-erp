# Go React MySQL Rewrite Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Rebuild the existing DT enterprise management system with Go, React, and MySQL while preserving current pages, routes, permissions, data, and business behavior.

**Architecture:** The new stack lives under `go-react-mysql-rewrite/` and runs beside the current Django system until every module passes parity verification. Go owns API, authentication, permissions, business workflows, file services, AI orchestration, and MySQL access; React owns the page shell and all migrated screens while keeping old URLs compatible through router/proxy rules.

**Tech Stack:** Go 1.26+, standard-library HTTP baseline, MySQL 8, Redis, React 19, TypeScript, Vite, Playwright-based parity checks, Python inventory tooling for reading the current Django codebase.

---

## Non-Negotiable Completion Gates

The rewrite is not complete until every item below has fresh verification evidence:

1. All current Django URLs have a Go/React equivalent or documented compatible redirect.
2. All 506 current templates have React page parity screenshots.
3. All 276 current Django models have MySQL schema, migration, data import, and repository coverage.
4. Login, captcha, session/JWT, password hash compatibility, roles, menus, button permissions, data permissions, and operation logs match existing behavior.
5. Every business module has list/create/edit/delete/detail/import/export/approval/file/AI behavior checked where applicable.
6. Existing media/static/OnlyOffice preview and callback flows work against migrated data.
7. Regression tests, API tests, frontend typecheck/build, browser smoke tests, and route parity checks pass repeatedly.
8. The Django system can remain online during migration, and module-by-module cutover can be rolled back.

## Task 1: Baseline Inventory

**Files:**
- Create: `go-react-mysql-rewrite/tools/inventory.py`
- Create: `go-react-mysql-rewrite/docs/current-system-inventory.md`

**Steps:**
1. Scan `apps/**/models.py`, `apps/**/models/*.py`, `apps/**/urls.py`, `apps/**/api_urls.py`, `templates/**/*.html`, `static/**`, and `dtcall/urls.py`.
2. Produce counts for models, URL declarations, templates, modules, static assets, migrations, tests, management commands, and middleware.
3. Commit with message `新增重构项目现状盘点工具`.

## Task 2: Rewrite Workspace

**Files:**
- Create: `go-react-mysql-rewrite/README.md`
- Create: `go-react-mysql-rewrite/docker-compose.yml`
- Create: `go-react-mysql-rewrite/.env.example`
- Create: `go-react-mysql-rewrite/verify.ps1`

**Steps:**
1. Document the side-by-side rewrite strategy.
2. Add local MySQL and Redis services.
3. Add one command that runs Go tests and frontend verification.
4. Commit with message `搭建新技术栈重构工作区`.

## Task 3: Go Backend Skeleton

**Files:**
- Create: `go-react-mysql-rewrite/backend/go.mod`
- Create: `go-react-mysql-rewrite/backend/cmd/server/main.go`
- Create: `go-react-mysql-rewrite/backend/internal/platform/config/config.go`
- Create: `go-react-mysql-rewrite/backend/internal/platform/httpserver/router.go`
- Create: `go-react-mysql-rewrite/backend/internal/platform/httpserver/router_test.go`
- Create: `go-react-mysql-rewrite/backend/internal/platform/db/mysql.go`
- Create: `go-react-mysql-rewrite/backend/internal/modules/manifest.go`

**Steps:**
1. Implement health, readiness, version, and module manifest endpoints.
2. Keep the skeleton dependency-light so tests run before driver selection.
3. Run `go test ./...`.
4. Commit with message `新增Go后端重构骨架`.

## Task 4: React Frontend Skeleton

**Files:**
- Create: `go-react-mysql-rewrite/frontend/package.json`
- Create: `go-react-mysql-rewrite/frontend/tsconfig.json`
- Create: `go-react-mysql-rewrite/frontend/tsconfig.node.json`
- Create: `go-react-mysql-rewrite/frontend/vite.config.ts`
- Create: `go-react-mysql-rewrite/frontend/index.html`
- Create: `go-react-mysql-rewrite/frontend/src/main.tsx`
- Create: `go-react-mysql-rewrite/frontend/src/app/App.tsx`
- Create: `go-react-mysql-rewrite/frontend/src/app/styles.css`
- Create: `go-react-mysql-rewrite/frontend/src/shared/api/client.ts`
- Create: `go-react-mysql-rewrite/frontend/src/shared/layout/AppShell.tsx`
- Create: `go-react-mysql-rewrite/frontend/src/modules/home/Dashboard.tsx`

**Steps:**
1. Build a dense enterprise app shell that preserves the current system's work-oriented layout.
2. Show migration status by module so parity progress is visible.
3. Run `npm ci`, `npm run typecheck`, and `npm run build`.
4. Commit with message `新增React前端重构骨架`.

## Task 5: Database Schema Migration

**Files:**
- Create: `go-react-mysql-rewrite/database/migrations/*.sql`
- Create: `go-react-mysql-rewrite/database/schema-map/*.md`
- Create: `go-react-mysql-rewrite/tools/export_django_schema.py`
- Create: `go-react-mysql-rewrite/tools/import_mysql_data.py`

**Steps:**
1. Export every Django model and migration into a normalized schema map.
2. Convert fields, constraints, indexes, choices, many-to-many tables, and JSON fields to MySQL 8.
3. Add importers preserving IDs and foreign-key relationships.
4. Run migration against empty MySQL and a copied production-size dataset.
5. Commit per module with Chinese messages.

## Task 6: Auth and Permission Parity

**Files:**
- Create: `backend/internal/auth/**`
- Create: `backend/internal/user/**`
- Create: `frontend/src/modules/auth/**`
- Create: `frontend/src/modules/system/permissions/**`

**Steps:**
1. Implement Django password hash verification.
2. Implement login, logout, captcha compatibility, JWT/session bridge, current user, menu tree, role permission, button permission, data permission, and operation logging.
3. Verify with old users from migrated data.
4. Commit with message `实现用户认证与权限等价迁移`.

## Task 7: Module Migration Order

Migrate each module using this loop: schema, repository, service, API, React page, route compatibility, data import, parity tests, screenshot tests, commit.

Order:
1. `system`, `common`, `user`, `department`, `position`
2. `home`, `message`, `personal`, `task`
3. `customer`, `contract`, `finance`, `payroll`
4. `project`, `approval`, `oa`
5. `disk`, `OnlyOffice`, storage configuration, media preview
6. `production`, `inventory`, `supply_chain`
7. `ai`, `ai_orchestrator`, `spider`, `hrbp`, `work`

## Task 8: Final Regression and Cutover

**Steps:**
1. Run repeated full verification: backend tests, frontend typecheck/build, browser smoke tests, screenshot parity, route parity, data parity, permission parity, import/export tests, file preview tests, AI workflow tests.
2. Run rollback rehearsal.
3. Produce migration report.
4. Commit with message `完成Go React MySQL全量重构验证`.

