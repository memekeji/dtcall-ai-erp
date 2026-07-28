$ErrorActionPreference = "Stop"

Push-Location "$PSScriptRoot\tools"
try {
    python -m unittest test_inventory.py
    python -m unittest test_generate_schema_maps.py
    python -m unittest test_generate_route_maps.py
    python -m unittest test_generate_template_maps.py
    python -m unittest test_export_menu_permissions.py
    python inventory.py --project-root ..\.. --output-dir ..\docs\inventory
    python generate_schema_maps.py --inventory-dir ..\docs\inventory --output-dir ..\database\schema-map\modules
    python generate_route_maps.py --inventory-dir ..\docs\inventory --output-dir ..\docs\route-map
    python generate_template_maps.py --inventory-dir ..\docs\inventory --output-dir ..\docs\template-map
    python export_menu_permissions.py --source ..\..\apps\system\context_processors.py --output ..\docs\inventory\menu-permissions.json
    python export_menu_permissions.py --source ..\..\apps\system\context_processors.py --output ..\backend\internal\auth\menu_permissions.json
    python -m unittest test_generate_module_seed_sql.py
    python -m unittest test_public_schema_migration.py
    python -m unittest test_personal_contact_schema_migration.py
    python -m unittest test_work_record_schema_migration.py
    python -m unittest test_personal_task_schema_migration.py
    python -m unittest test_personal_note_schema_migration.py
    python -m unittest test_work_report_schema_migration.py
    python generate_module_seed_sql.py --modules-json ..\database\rewrite-modules.json --output ..\database\migrations\000002_seed_rewrite_modules.sql
} finally {
    Pop-Location
}

Push-Location "$PSScriptRoot\backend"
try {
    go test ./...
} finally {
    Pop-Location
}

Push-Location "$PSScriptRoot\frontend"
try {
    if (-not (Test-Path "node_modules")) {
        npm install
    }
    npm test
    npm run typecheck
    npm run build
} finally {
    Pop-Location
}
