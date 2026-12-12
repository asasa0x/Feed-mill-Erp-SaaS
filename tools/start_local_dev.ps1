# Starts the complete local Feed Mill ERP SaaS stack cleanly:
#   1. Persistent local PostgreSQL via PGlite (127.0.0.1:54329, data in tools\pglite-server\.pgdata)
#   2. Alembic database migrations (Phases 1-6)
#   3. Flask REST API (http://127.0.0.1:5000)
#   4. Next.js frontend dev server (http://localhost:3000)
#
# Usage:
#   .\tools\start_local_dev.ps1
#   (If execution policy is Restricted: powershell -ExecutionPolicy Bypass -File .\tools\start_local_dev.ps1)
#
# Data safety guarantee: NEVER deletes, resets, or overwrites .pgdata.

$ErrorActionPreference = "Stop"

$Root = Split-Path -Parent $PSScriptRoot
$PgliteDir = Join-Path $Root "tools\pglite-server"
$PgDataDir = Join-Path $PgliteDir ".pgdata"
$BackendDir = Join-Path $Root "backend"
$FrontendDir = Join-Path $Root "frontend"
$LogDir = Join-Path $Root "tools\.dev-logs"

$PgHost = "127.0.0.1"
$PgPort = 54329
$FlaskPort = 5000
$FrontendPort = 3000
$DefaultDbUrl = "postgresql+psycopg2://postgres:postgres@${PgHost}:${PgPort}/postgres"

if (-not (Test-Path $LogDir)) {
    New-Item -ItemType Directory -Path $LogDir -Force | Out-Null
}

function Show-LogTail {
    param([string]$OutLog, [string]$ErrLog)
    if ($ErrLog -and (Test-Path $ErrLog)) {
        $errLines = Get-Content -Path $ErrLog -Tail 30 -ErrorAction SilentlyContinue
        if ($errLines) {
            Write-Host "--- STDERR ($ErrLog) ---" -ForegroundColor Red
            $errLines | ForEach-Object { Write-Host $_ -ForegroundColor Red }
        }
    }
    if ($OutLog -and (Test-Path $OutLog)) {
        $outLines = Get-Content -Path $OutLog -Tail 25 -ErrorAction SilentlyContinue
        if ($outLines) {
            Write-Host "--- STDOUT ($OutLog) ---" -ForegroundColor Yellow
            $outLines | ForEach-Object { Write-Host $_ -ForegroundColor Yellow }
        }
    }
}

function Get-ListeningPid {
    param([int]$Port)
    $conns = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue
    if (-not $conns) { return @() }
    return @($conns | Select-Object -ExpandProperty OwningProcess -Unique | Where-Object { $_ -gt 0 })
}

function Stop-ProjectPortListeners {
    param(
        [int]$Port,
        [string]$ServiceName,
        [string]$CommandPattern
    )
    $pids = Get-ListeningPid -Port $Port
    if (-not $pids -or $pids.Count -eq 0) {
        return
    }

    foreach ($procId in $pids) {
        $procInfo = Get-CimInstance Win32_Process -Filter "ProcessId = $procId" -ErrorAction SilentlyContinue
        $cmd = if ($procInfo -and $procInfo.CommandLine) { $procInfo.CommandLine } else { "" }
        $name = if ($procInfo -and $procInfo.Name) { $procInfo.Name } else { "unknown" }

        $isProjectProcess = ($cmd -match $CommandPattern) -or ($cmd -like "*$Root*")
        if (-not $isProjectProcess) {
            throw "Port $Port is already occupied by an unrelated process (PID $procId, $name): $cmd. Stop it manually before starting $ServiceName."
        }

        Write-Host "  Stopping existing $ServiceName process tree on port $Port (PID $procId)..." -ForegroundColor DarkYellow
        $targetPid = $procId
        if ($procInfo -and $procInfo.ParentProcessId) {
            $parentInfo = Get-CimInstance Win32_Process -Filter "ProcessId = $($procInfo.ParentProcessId)" -ErrorAction SilentlyContinue
            $parentCmd = if ($parentInfo -and $parentInfo.CommandLine) { $parentInfo.CommandLine } else { "" }
            if ($parentCmd -match $CommandPattern) {
                $targetPid = $procInfo.ParentProcessId
            }
        }
        $prevEap = $ErrorActionPreference
        $ErrorActionPreference = "Continue"
        & taskkill /T /F /PID $targetPid 2>$null | Out-Null
        if ($targetPid -ne $procId) {
            & taskkill /T /F /PID $procId 2>$null | Out-Null
        }
        $ErrorActionPreference = $prevEap
    }

    $deadline = (Get-Date).AddSeconds(15)
    while ((Get-Date) -lt $deadline) {
        if ((Get-ListeningPid -Port $Port).Count -eq 0) {
            return
        }
        Start-Sleep -Milliseconds 300
    }
    throw "Port $Port did not become free after stopping existing $ServiceName process."
}

function Test-TcpPort {
    param([string]$TargetHost, [int]$TargetPort)
    $client = New-Object System.Net.Sockets.TcpClient
    try {
        $async = $client.BeginConnect($TargetHost, $TargetPort, $null, $null)
        if ($async.AsyncWaitHandle.WaitOne(1000, $false)) {
            $client.EndConnect($async)
            return $true
        }
        return $false
    } catch {
        return $false
    } finally {
        $client.Close()
    }
}

function Test-ProcessAlive {
    param([int]$ProcessId)
    $p = Get-Process -Id $ProcessId -ErrorAction SilentlyContinue
    return ($null -ne $p -and -not $p.HasExited)
}

function Start-DetachedService {
    param(
        [string]$CommandBody,
        [string]$WorkingDirectory,
        [string]$OutLog,
        [string]$ErrLog
    )
    Remove-Item -Path $OutLog, $ErrLog -Force -ErrorAction SilentlyContinue
    $fullCmd = "cmd.exe /d /s /c `"$CommandBody 1>`"$OutLog`" 2>`"$ErrLog`"`""
    $startup = New-CimInstance -ClassName Win32_ProcessStartup -Property @{ ShowWindow = [uint16]0 } -ClientOnly
    $res = Invoke-CimMethod -ClassName Win32_Process -MethodName Create -Arguments @{
        CommandLine = $fullCmd
        CurrentDirectory = $WorkingDirectory
        ProcessStartupInformation = $startup
    }
    if ($res.ReturnValue -ne 0 -or -not $res.ProcessId) {
        throw "Failed to launch detached process (Win32_Process.Create ReturnValue=$($res.ReturnValue)): $CommandBody"
    }
    return [int]$res.ProcessId
}

function Resolve-BackendDatabaseUrl {
    $envFile = Join-Path $BackendDir ".env"
    if (Test-Path $envFile) {
        foreach ($line in Get-Content -Path $envFile -ErrorAction SilentlyContinue) {
            $trimmed = $line.Trim()
            if ($trimmed -match '^DATABASE_URL\s*=\s*(.+)$') {
                $val = $Matches[1].Trim().Trim('"').Trim("'")
                if ($val) { return $val }
            }
        }
    }
    if ($env:DATABASE_URL) { return $env:DATABASE_URL }
    return $DefaultDbUrl
}

# 0. Verify required runtimes and installed dependencies
Write-Host "=== Feed Mill ERP SaaS - Local Development Startup ===" -ForegroundColor Green
$NodeExe = (Get-Command "node" -ErrorAction SilentlyContinue).Source
$PythonExe = (Get-Command "python" -ErrorAction SilentlyContinue).Source
if (-not $NodeExe) {
    Write-Error "Required command 'node' was not found in PATH."
    exit 1
}
if (-not $PythonExe) {
    Write-Error "Required command 'python' was not found in PATH."
    exit 1
}
if (-not (Test-Path (Join-Path $PgliteDir "node_modules\@electric-sql\pglite"))) {
    Write-Error "PGlite dependencies missing in $PgliteDir. Run 'npm install' inside tools\pglite-server."
    exit 1
}
$NextBinRel = "node_modules\next\dist\bin\next"
if (-not (Test-Path (Join-Path $FrontendDir $NextBinRel))) {
    Write-Error "Next.js dependencies missing in $FrontendDir. Run 'npm install' inside frontend."
    exit 1
}

# Clean up any previously running project instances in dependency order (Flask & Next first, then PGlite)
Write-Host "0. Checking ports ($FlaskPort, $FrontendPort, $PgPort) for duplicate project processes..." -ForegroundColor Cyan
Stop-ProjectPortListeners -Port $FlaskPort -ServiceName "Flask API" -CommandPattern "wsgi\.py"
Stop-ProjectPortListeners -Port $FrontendPort -ServiceName "Next.js frontend" -CommandPattern "(next|start-server\.js)"
Stop-ProjectPortListeners -Port $PgPort -ServiceName "PGlite PostgreSQL" -CommandPattern "server\.mjs"

# 1. Start persistent PostgreSQL (PGlite) on 127.0.0.1:54329 (NEVER touches/deletes .pgdata)
Write-Host "1. Starting local persistent PostgreSQL (PGlite) on ${PgHost}:${PgPort}..." -ForegroundColor Cyan
Write-Host "   Persistent data directory: $PgDataDir" -ForegroundColor DarkGray

$PgOutLog = Join-Path $LogDir "pglite.out.log"
$PgErrLog = Join-Path $LogDir "pglite.err.log"
$pgCmd = "set `"PG_HOST=$PgHost`"& set `"PG_PORT=$PgPort`"& set `"PG_DATA_DIR=$PgDataDir`"& set `"PG_MAX_CONNECTIONS=20`"& `"$NodeExe`" --liftoff-only server.mjs"
$pgWrapperPid = Start-DetachedService -CommandBody $pgCmd -WorkingDirectory $PgliteDir -OutLog $PgOutLog -ErrLog $PgErrLog

$pgReady = $false
$pgDeadline = (Get-Date).AddSeconds(45)
while ((Get-Date) -lt $pgDeadline) {
    if (-not (Test-ProcessAlive -ProcessId $pgWrapperPid) -and (Get-ListeningPid -Port $PgPort).Count -eq 0) {
        Write-Host "[ERROR] PGlite process exited unexpectedly during startup." -ForegroundColor Red
        Show-LogTail -OutLog $PgOutLog -ErrLog $PgErrLog
        exit 1
    }
    if (Test-TcpPort -TargetHost $PgHost -TargetPort $PgPort) {
        $pgReady = $true
        break
    }
    Start-Sleep -Milliseconds 500
}
if (-not $pgReady) {
    Write-Host "[ERROR] Timed out waiting for PGlite to listen on ${PgHost}:${PgPort}." -ForegroundColor Red
    Show-LogTail -OutLog $PgOutLog -ErrLog $PgErrLog
    exit 1
}

# Verify real PostgreSQL wire-protocol readiness via psycopg2 SELECT version()
$pgCheckScript = "import psycopg2; c=psycopg2.connect('postgresql://postgres:postgres@${PgHost}:${PgPort}/postgres', connect_timeout=5); cur=c.cursor(); cur.execute('SELECT version()'); print(cur.fetchone()[0]); c.close()"
$ErrorActionPreference = "Continue"
$pgVerOutput = & $PythonExe -c $pgCheckScript 2>&1
$pgCheckExit = $LASTEXITCODE
$ErrorActionPreference = "Stop"
if ($pgCheckExit -ne 0) {
    Write-Host "[ERROR] PGlite TCP port is open, but psycopg2 connection failed:" -ForegroundColor Red
    Write-Host ($pgVerOutput | Out-String) -ForegroundColor Red
    Show-LogTail -OutLog $PgOutLog -ErrLog $PgErrLog
    exit 1
}
$pgListenPid = (Get-ListeningPid -Port $PgPort | Select-Object -First 1)
Write-Host "   [OK] PGlite ready (PID $pgListenPid): $($pgVerOutput | Select-Object -First 1)" -ForegroundColor Green

# 2. Run Alembic database migrations (Phases 1-6)
$ResolvedDbUrl = Resolve-BackendDatabaseUrl
$env:DATABASE_URL = $ResolvedDbUrl

Write-Host "2. Running Alembic database migrations (Phases 1-6)..." -ForegroundColor Cyan
Push-Location $BackendDir
try {
    $ErrorActionPreference = "Continue"
    & $PythonExe -m alembic -c migrations/alembic.ini upgrade head
    $alembicExit = $LASTEXITCODE
    $ErrorActionPreference = "Stop"
    if ($alembicExit -ne 0) {
        Write-Host "[ERROR] Alembic migration failed (exit code $alembicExit)." -ForegroundColor Red
        exit 1
    }
} finally {
    Pop-Location
}
Write-Host "   [OK] Alembic migrations are up to date (head)." -ForegroundColor Green

# 3. Start Flask REST API on http://127.0.0.1:5000
Write-Host "3. Starting Flask REST API on http://127.0.0.1:${FlaskPort}..." -ForegroundColor Cyan
$FlaskOutLog = Join-Path $LogDir "flask.out.log"
$FlaskErrLog = Join-Path $LogDir "flask.err.log"
$flaskCmd = "set `"DATABASE_URL=$ResolvedDbUrl`"& set `"PORT=$FlaskPort`"& `"$PythonExe`" wsgi.py"
$flaskWrapperPid = Start-DetachedService -CommandBody $flaskCmd -WorkingDirectory $BackendDir -OutLog $FlaskOutLog -ErrLog $FlaskErrLog

$flaskReady = $false
$flaskHealth = $null
$flaskDeadline = (Get-Date).AddSeconds(45)
while ((Get-Date) -lt $flaskDeadline) {
    if (-not (Test-ProcessAlive -ProcessId $flaskWrapperPid) -and (Get-ListeningPid -Port $FlaskPort).Count -eq 0) {
        Write-Host "[ERROR] Flask API exited unexpectedly during startup." -ForegroundColor Red
        Show-LogTail -OutLog $FlaskOutLog -ErrLog $FlaskErrLog
        exit 1
    }
    try {
        $resp = Invoke-WebRequest -Uri "http://127.0.0.1:${FlaskPort}/api/v1/health" -UseBasicParsing -TimeoutSec 5 -ErrorAction Stop
        if ($resp.StatusCode -eq 200) {
            $flaskHealth = $resp.Content
            $flaskReady = $true
            break
        }
    } catch {
        Start-Sleep -Milliseconds 600
    }
}
if (-not $flaskReady) {
    Write-Host "[ERROR] Timed out waiting for Flask health endpoint on http://127.0.0.1:${FlaskPort}/api/v1/health." -ForegroundColor Red
    Show-LogTail -OutLog $FlaskOutLog -ErrLog $FlaskErrLog
    exit 1
}
$flaskListenPid = (Get-ListeningPid -Port $FlaskPort | Select-Object -First 1)
Write-Host "   [OK] Flask API healthy (PID $flaskListenPid): $flaskHealth" -ForegroundColor Green

# 4. Start Next.js frontend on http://localhost:3000
Write-Host "4. Starting Next.js frontend on http://localhost:${FrontendPort}..." -ForegroundColor Cyan
# Clear stale production webpack cache (BUILD_ID) if present so dev Turbopack starts cleanly
$NextBuildId = Join-Path $FrontendDir ".next\BUILD_ID"
if (Test-Path $NextBuildId) {
    Write-Host "   Clearing stale production frontend\.next cache before starting dev server..." -ForegroundColor DarkGray
    Remove-Item -Path (Join-Path $FrontendDir ".next") -Recurse -Force -ErrorAction SilentlyContinue
}

$NextOutLog = Join-Path $LogDir "nextjs.out.log"
$NextErrLog = Join-Path $LogDir "nextjs.err.log"
$nextCmd = "`"$NodeExe`" $NextBinRel dev --turbopack --port $FrontendPort"
$nextWrapperPid = Start-DetachedService -CommandBody $nextCmd -WorkingDirectory $FrontendDir -OutLog $NextOutLog -ErrLog $NextErrLog

$nextReady = $false
$nextDeadline = (Get-Date).AddSeconds(90)
while ((Get-Date) -lt $nextDeadline) {
    if (-not (Test-ProcessAlive -ProcessId $nextWrapperPid) -and (Get-ListeningPid -Port $FrontendPort).Count -eq 0) {
        Write-Host "[ERROR] Next.js frontend exited unexpectedly during startup." -ForegroundColor Red
        Show-LogTail -OutLog $NextOutLog -ErrLog $NextErrLog
        exit 1
    }
    if (Test-TcpPort -TargetHost "127.0.0.1" -TargetPort $FrontendPort) {
        try {
            $resp = Invoke-WebRequest -Uri "http://127.0.0.1:${FrontendPort}/login" -UseBasicParsing -TimeoutSec 45 -ErrorAction Stop
            if ($resp.StatusCode -ge 200 -and $resp.StatusCode -lt 400) {
                $nextReady = $true
                break
            }
        } catch {
            Start-Sleep -Milliseconds 800
        }
    } else {
        Start-Sleep -Milliseconds 500
    }
}
if (-not $nextReady) {
    Write-Host "[ERROR] Timed out waiting for Next.js frontend on http://localhost:${FrontendPort}/login." -ForegroundColor Red
    Show-LogTail -OutLog $NextOutLog -ErrLog $NextErrLog
    exit 1
}
$nextListenPid = (Get-ListeningPid -Port $FrontendPort | Select-Object -First 1)
Write-Host "   [OK] Next.js frontend responding (PID $nextListenPid)." -ForegroundColor Green

Write-Host ""
Write-Host "==========================================================" -ForegroundColor Green
Write-Host "All Feed Mill ERP SaaS services are running and verified!" -ForegroundColor Green
Write-Host "  Frontend : http://localhost:${FrontendPort} (Login: /login, Register: /register)" -ForegroundColor White
Write-Host "  Backend  : http://127.0.0.1:${FlaskPort}/api/v1/health" -ForegroundColor White
Write-Host "  Database : ${PgHost}:${PgPort} (Persistent: $PgDataDir)" -ForegroundColor White
Write-Host "  Logs     : $LogDir" -ForegroundColor DarkGray
Write-Host "==========================================================" -ForegroundColor Green



//server running command
cd "<PROJECT_ROOT>"; powershell -ExecutionPolicy Bypass -File ".\tools\start_local_dev.ps1"