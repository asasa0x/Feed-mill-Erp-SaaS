# Starts the full local Feed Mill ERP SaaS stack (PostgreSQL PGlite + Alembic + Flask API + Next.js)
$Root = Split-Path -Parent $PSScriptRoot

Write-Host "1. Starting local persistent PostgreSQL (PGlite) on 127.0.0.1:54329..." -ForegroundColor Cyan
$env:PG_DATA_DIR = "./.pgdata"
Start-Process -FilePath "node" -ArgumentList "--liftoff-only", "server.mjs" -WorkingDirectory "$Root\tools\pglite-server" -WindowStyle Normal
Start-Sleep -Seconds 3

Write-Host "2. Running Alembic database migrations (Phases 1-4)..." -ForegroundColor Cyan
Push-Location "$Root\backend"
python -m alembic -c migrations/alembic.ini upgrade head
if ($LASTEXITCODE -ne 0) {
    Pop-Location
    Write-Error "Alembic migration failed."
    exit 1
}
Pop-Location

Write-Host "3. Starting Flask REST API on http://127.0.0.1:5000..." -ForegroundColor Cyan
Start-Process -FilePath "python" -ArgumentList "wsgi.py" -WorkingDirectory "$Root\backend" -WindowStyle Normal
Start-Sleep -Seconds 2

Write-Host "4. Starting Next.js frontend on http://localhost:3000..." -ForegroundColor Cyan
Start-Process -FilePath "npm.cmd" -ArgumentList "run", "dev" -WorkingDirectory "$Root\frontend" -WindowStyle Normal

Write-Host "All services launched. Open http://localhost:3000/register to create your organization." -ForegroundColor Green
