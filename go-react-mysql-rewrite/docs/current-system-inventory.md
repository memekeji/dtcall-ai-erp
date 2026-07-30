# Current System Inventory

This file records the initial repository baseline observed before the Go + React + MySQL rewrite starts.

## High-Level Counts

- Django templates detected by `tools/inventory.py`: 504
- Django model classes detected with `models.Model`: 279
- Model source files containing active model classes: 35
- Application modules under `apps/`: 28
- Route declaration count: 1356
- Django migration files: 97
- Test files: 27
- Management commands: 35
- Middleware files: 8
- Main route entry: `dtcall/urls.py`
- Existing database artifact in repository root: `db.sqlite3`

## Core Modules To Preserve

- `ai`
- `ai_orchestrator`
- `approval`
- `common`
- `contract`
- `customer`
- `department`
- `disk`
- `enterprise`
- `finance`
- `finance_new`
- `home`
- `hrbp`
- `inventory`
- `message`
- `oa`
- `payroll`
- `personal`
- `position`
- `production`
- `project`
- `public`
- `spider`
- `supply_chain`
- `system`
- `task`
- `user`
- `work`

## Inventory Command

Run from `go-react-mysql-rewrite/tools`:

```powershell
python inventory.py --project-root ..\..
```

The generated numbers are the baseline for tracking full rewrite parity. If another counting method reports a different number, investigate the rule difference before declaring coverage.

To refresh machine-readable inventory artifacts:

```powershell
python inventory.py --project-root ..\.. --output-dir ..\docs\inventory
```

## Parity Risks

- Many old `adm/`, `basedata/`, `dashboard/`, and module-specific routes are compatibility redirects. The new stack must preserve them until old links, menus, bookmarks, and integrations are verified.
- Permissions are spread across middleware, decorators, menu data, template tags, and role assignment pages.
- Several modules mix HTML page views and JSON endpoints in the same Django views.
- File storage, media previews, archives, OnlyOffice callbacks, and share links require integration testing beyond normal CRUD tests.
- AI workflow, vector/knowledge, model configuration, STT/TTS, and orchestration services are stateful and vendor-dependent.
