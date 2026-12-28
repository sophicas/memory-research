<#
.SYNOPSIS
    Zero-admin, user-scoped setup for Global Memory Industry Intelligence System on Windows 10/11.
.DESCRIPTION
    1. Creates Python 3.12 virtual environment (.venv) using `py -3.12`.
    2. Upgrades pip and installs pinned dependencies from requirements.txt.
    3. Copies .env.example to .env ONLY if .env does not already exist.
    4. Verifies pre-built frontend/dist/index.html exists (zero Node.js required at runtime).
    5. Builds an explicitly labelled SYNTHETIC demo snapshot if no active snapshot exists yet.
#>
[CmdletBinding()]
param()

$ErrorActionPreference = "Stop"

$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
Set-Location -LiteralPath $RepoRoot

Write-Host "=== Global Memory Industry Intelligence — Windows Setup ===" -ForegroundColor Cyan
Write-Host "Repository root: $RepoRoot"

# 1. Verify Python 3.12 launcher is available (user-scoped, no admin needed)
$PyLauncher = Get-Command "py" -ErrorAction SilentlyContinue
if (-not $PyLauncher) {
    throw "Python launcher 'py' not found. Please install Python 3.12 (per-user install, no admin required)."
}

& py -3.12 --version
if ($LASTEXITCODE -ne 0) {
    throw "Python 3.12 is not installed or not registered with 'py -3.12'."
}

# 2. Create .venv if absent
$VenvDir = Join-Path $RepoRoot ".venv"
$VenvPython = Join-Path $VenvDir "Scripts\python.exe"
if (-not (Test-Path -LiteralPath $VenvPython)) {
    Write-Host "Creating virtual environment (.venv) with py -3.12..."
    & py -3.12 -m venv $VenvDir
    if ($LASTEXITCODE -ne 0) {
        throw "Failed to create virtual environment at $VenvDir."
    }
} else {
    Write-Host "Using existing virtual environment at $VenvDir."
}

# 3. Upgrade pip and install pinned requirements.txt
$ReqFile = Join-Path $RepoRoot "requirements.txt"
if (-not (Test-Path -LiteralPath $ReqFile)) {
    throw "Pinned lockfile not found: $ReqFile"
}

Write-Host "Upgrading pip..."
& $VenvPython -m pip install --upgrade pip
if ($LASTEXITCODE -ne 0) {
    throw "Failed to upgrade pip."
}

Write-Host "Installing pinned dependencies from requirements.txt..."
& $VenvPython -m pip install -r $ReqFile
if ($LASTEXITCODE -ne 0) {
    throw "Failed to install dependencies from requirements.txt."
}

# 4. Copy .env.example -> .env ONLY if .env does not already exist
$EnvExample = Join-Path $RepoRoot ".env.example"
$EnvTarget = Join-Path $RepoRoot ".env"
if (-not (Test-Path -LiteralPath $EnvTarget)) {
    if (Test-Path -LiteralPath $EnvExample) {
        Copy-Item -LiteralPath $EnvExample -Destination $EnvTarget -Force:$false
        Write-Host "Created .env from .env.example (placeholder keys only)."
    } else {
        Write-Warning ".env.example not found; skipping .env initialization."
    }
} else {
    Write-Host "Existing .env preserved (not overwritten)."
}

# 5. Verify pre-compiled frontend/dist/index.html and all referenced JS/CSS assets (zero Node.js required at runtime)
$DistIndex = Join-Path $RepoRoot "frontend\dist\index.html"
$ReadinessOut = & $VenvPython -c "import json, sys; from pathlib import Path; sys.path.insert(0, 'src'); from memory_intel.core.readiness import check_frontend_bundle; r = check_frontend_bundle(Path('frontend/dist')); print(json.dumps(r)); sys.exit(0 if r['ready'] else 1)"
if ($LASTEXITCODE -ne 0) {
    throw "Frontend bundle readiness check failed: $ReadinessOut"
}
Write-Host "Verified pre-built UI bundle: $DistIndex"

# 6. Build demo synthetic snapshot if no active snapshot exists yet
$SnapshotPointer = Join-Path $RepoRoot "data\snapshots\last_good.pointer"
if (-not (Test-Path -LiteralPath $SnapshotPointer)) {
    Write-Host "No active snapshot found. Building SYNTHETIC demo snapshot offline..."
    $CliScript = Join-Path $RepoRoot "scripts\cli.py"
    & $VenvPython $CliScript build-demo-snapshot
    if ($LASTEXITCODE -ne 0) {
        throw "Failed to build synthetic demo snapshot."
    }
} else {
    Write-Host "Existing active snapshot detected at $SnapshotPointer."
}

Write-Host ""
Write-Host "Setup complete! Launch the localhost server with:" -ForegroundColor Green
Write-Host "  scripts\windows\run.bat"
Write-Host "or:"
Write-Host "  powershell -NoProfile -ExecutionPolicy Bypass -File scripts\windows\start.ps1"
Write-Host "Server binds strictly to http://127.0.0.1:8000 (localhost only)."
