$ErrorActionPreference = "Stop"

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

