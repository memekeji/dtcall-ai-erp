# DTCall Go + React + MySQL Rewrite

This folder is the side-by-side rewrite workspace for rebuilding the current Django-based DT enterprise management system with Go, React, and MySQL.

The current system remains the source of truth until a module passes parity checks for routes, pages, permissions, data, workflows, and regression tests.

## Current Scope

- Existing system: Django 5.2, templates/LayUI-style pages, SQLite/PostgreSQL/MySQL-compatible settings.
- Target backend: Go HTTP API, MySQL 8 persistence, Redis cache/session/event support.
- Target frontend: React + TypeScript + Vite, preserving current work-oriented enterprise UI and old route compatibility.
- Migration mode: side-by-side, module-by-module, rollbackable.

## Directory Layout

```text
go-react-mysql-rewrite/
├── backend/              # Go API service
├── frontend/             # React TypeScript app
├── docs/                 # Rewrite checklists and implementation notes
├── tools/                # Inventory and migration tooling
├── docker-compose.yml    # Local MySQL/Redis/runtime services
├── .env.example          # Local environment template
└── verify.ps1            # Verification entrypoint
```

## Completion Rule

Do not mark the rewrite complete just because this workspace builds. Completion requires full parity against the current system:

- all routes
- all templates/pages
- all data models and migrations
- all permissions
- all workflows
- all uploads/previews
- all AI, messaging, approval, and background tasks
- repeated regression verification

## First Commands

```powershell
cd go-react-mysql-rewrite
Copy-Item .env.example .env
docker compose up -d mysql redis
.\verify.ps1
```

