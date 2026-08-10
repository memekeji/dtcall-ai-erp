# Database Migration Workspace

This directory contains MySQL migration assets for the Go + React rewrite.

## Rules

- Preserve legacy integer primary keys during data import.
- Preserve every foreign-key relationship before module cutover.
- Keep Django password hashes compatible until all users have logged in through the Go service at least once.
- Store migration coverage in `rewrite_module_migration_status`.
- Do not mark a module migrated until schema, data, API, React pages, permissions, and regression checks all pass.

## Directory Layout

```text
database/
├── migrations/      # MySQL DDL and data migration control tables
└── schema-map/      # Django-to-MySQL mapping notes by module
```

## Apply migrations

From `backend`, run `go run ./cmd/migrate`. Set `MIGRATIONS_DIR` when the SQL
directory is outside the default `../database/migrations` path. Applied files
are tracked by full filename in `rewrite_schema_migrations`, so duplicate
numeric prefixes remain deterministic and idempotent.

