<#
.SYNOPSIS
    Feed Mill ERP SaaS — Safe Pre-Migration Backup + Alembic Upgrade Wrapper for Windows Server VPS.
.EXAMPLE
    $env:PG_BACKUP_DATABASE_URL = "postgresql://postgres:PASS@127.0.0.1:5432/feedmill_erp"
    $env:DATABASE_URL = "postgresql+psycopg2://postgres:PASS@127.0.0.1:5432/feedmill_erp"
    .\tools\vps\windows\pre_migration_backup.ps1
#>
[CmdletBinding()]
param(
    [string]$PythonExe = $(if ($env:PYTHON_EXE) { $env:PYTHON_EXE } else { "python" })
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

if ([string]::IsNullOrWhiteSpace($env:PG_BACKUP_DATABASE_URL)) {
    throw "PG_BACKUP_DATABASE_URL must be set."
}
if ([string]::IsNullOrWhiteSpace($env:DATABASE_URL)) {
    throw "DATABASE_URL (migration role) must be set."
}

$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$repoRoot = (Resolve-Path (Join-Path $scriptDir "..\..\..")).Path
$backendDir = Join-Path $repoRoot "backend"

Write-Output "[1/2] Taking mandatory pre-migration backup..."
& (Join-Path $scriptDir "backup_db.ps1") -Tag "pre-migration"
if ($LASTEXITCODE -ne 0) {
    throw "Pre-migration backup failed; aborting Alembic upgrade."
}

Write-Output "[2/2] Running Alembic upgrade head..."
Push-Location $backendDir
try {
    & $PythonExe -m alembic -c "migrations\alembic.ini" upgrade head
    if ($LASTEXITCODE -ne 0) {
        throw "Alembic upgrade head failed with exit code $LASTEXITCODE"
    }
} finally {
    Pop-Location
}

Write-Output "Pre-migration backup and schema upgrade completed successfully."
