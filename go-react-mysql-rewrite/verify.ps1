$ErrorActionPreference = "Stop"

Push-Location "$PSScriptRoot\tools"
try {
    python -m unittest test_inventory.py
    python inventory.py --project-root ..\.. --output-dir ..\docs\inventory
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
    npm run typecheck
    npm run build
} finally {
    Pop-Location
}
