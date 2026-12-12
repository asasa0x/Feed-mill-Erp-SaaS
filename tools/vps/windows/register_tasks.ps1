<#
.SYNOPSIS
    Registers Windows Task Scheduler jobs for Feed Mill ERP on Windows Server 2022/2025:
      1. FeedMillERP-DailyBackup     (Daily 02:00 local time — runs backup_db.ps1)
      2. FeedMillERP-BackendAPI      (At system startup — runs Waitress WSGI server)
      3. FeedMillERP-FrontendWeb     (At system startup — runs Next.js production server)
.NOTES
    Run in an elevated Administrator PowerShell prompt on your Windows Server VPS.
    For Waitress/Next.js production services, you may also use NSSM (see WINDOWS_VPS_DEPLOY_GUIDE.md).
#>
[CmdletBinding()]
param(
    [string]$AppRoot = "C:\Apps\FeedMillERP",
    [string]$PythonExe = "C:\Apps\FeedMillERP\backend\.venv\Scripts\python.exe",
    [string]$NpmCmd = "C:\Program Files\nodejs\npm.cmd",
    [string]$BackupTime = "02:00",
    [switch]$WhatIfOnly
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$backendDir = Join-Path $AppRoot "backend"
$frontendDir = Join-Path $AppRoot "frontend"
$backupScript = Join-Path $AppRoot "tools\vps\windows\backup_db.ps1"

$tasks = @(
    @{
        Name        = "FeedMillERP-DailyBackup"
        Description = "Daily encrypted PostgreSQL 16 backup for Feed Mill ERP"
        Execute     = "powershell.exe"
        Arguments   = "-NoProfile -ExecutionPolicy Bypass -File `"$backupScript`" -Tag daily"
        WorkingDir  = $AppRoot
        Trigger     = New-ScheduledTaskTrigger -Daily -At $BackupTime
    },
    @{
        Name        = "FeedMillERP-BackendAPI"
        Description = "Auto-start Feed Mill ERP Flask/Waitress backend on server boot"
        Execute     = $PythonExe
        Arguments   = "wsgi.py"
        WorkingDir  = $backendDir
        Trigger     = New-ScheduledTaskTrigger -AtStartup
    },
    @{
        Name        = "FeedMillERP-FrontendWeb"
        Description = "Auto-start Feed Mill ERP Next.js frontend on server boot"
        Execute     = $NpmCmd
        Arguments   = "run start"
        WorkingDir  = $frontendDir
        Trigger     = New-ScheduledTaskTrigger -AtStartup
    }
)

if ($WhatIfOnly) {
    Write-Output "Dry-run preview (no tasks registered):"
    $tasks | ForEach-Object {
        Write-Output "  - $($_.Name): $($_.Execute) $($_.Arguments) [cwd=$($_.WorkingDir)]"
    }
    return
}

$principal = New-ScheduledTaskPrincipal -UserId "SYSTEM" -LogonType ServiceAccount -RunLevel Highest
$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1) -ExecutionTimeLimit ([TimeSpan]::Zero)

foreach ($t in $tasks) {
    $action = New-ScheduledTaskAction -Execute $t.Execute -Argument $t.Arguments -WorkingDirectory $t.WorkingDir
    Register-ScheduledTask -TaskName $t.Name -Description $t.Description -Action $action -Trigger $t.Trigger -Principal $principal -Settings $settings -Force | Out-Null
    Write-Output "[OK] Registered Windows Scheduled Task: $($t.Name)"
}

Write-Output "All Windows Server tasks registered. Set machine-level PG_BACKUP_DATABASE_URL & BACKUP_ENCRYPTION_PASSPHRASE before running FeedMillERP-DailyBackup."
