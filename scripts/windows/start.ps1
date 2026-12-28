<#
.SYNOPSIS
    Launch Global Memory Industry Intelligence System strictly on http://127.0.0.1:8000.
.DESCRIPTION
    Activates the local Python virtual environment (.venv), verifies pre-built UI assets,
    opens http://127.0.0.1:8000 in the default browser, and runs Uvicorn bound strictly
    to localhost (127.0.0.1:8000). Requires no administrator privileges and no Node.js.
#>
[CmdletBinding()]
param(
    [switch]$NoBrowser
)

$ErrorActionPreference = "Stop"

$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
Set-Location -LiteralPath $RepoRoot

$BindHost = "127.0.0.1"
$BindPort = 8000
$AppUrl = "http://${BindHost}:${BindPort}"

$VenvActivate = Join-Path $RepoRoot ".venv\Scripts\Activate.ps1"
$VenvPython = Join-Path $RepoRoot ".venv\Scripts\python.exe"
if (-not (Test-Path -LiteralPath $VenvPython)) {
    throw "Virtual environment not found at .venv. Run scripts\windows\setup.ps1 first."
}

$DistIndex = Join-Path $RepoRoot "frontend\dist\index.html"
$ReadinessOut = & $VenvPython -c "import json, sys; from pathlib import Path; sys.path.insert(0, 'src'); from memory_intel.core.readiness import check_frontend_bundle; r = check_frontend_bundle(Path('frontend/dist')); print(json.dumps(r)); sys.exit(0 if r['ready'] else 1)"
if ($LASTEXITCODE -ne 0) {
    throw "Frontend bundle readiness check failed: $ReadinessOut"
}

Write-Host "Activating .venv..."
. $VenvActivate

Write-Host "Starting Global Memory Industry Intelligence on $AppUrl (localhost only)..."
Write-Host "Press Ctrl+C to stop the server."

if (-not $NoBrowser) {
    Start-Process $AppUrl
}

& $VenvPython -m uvicorn memory_intel.api.app:app --app-dir src --host 127.0.0.1 --port 8000
