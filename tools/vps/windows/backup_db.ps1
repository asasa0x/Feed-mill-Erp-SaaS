<#
.SYNOPSIS
    Feed Mill ERP SaaS — Automated PostgreSQL 16 Backup Script for Windows Server VPS.
.DESCRIPTION
    Creates a compressed PostgreSQL custom archive (.dump), verifies archive readability
    with pg_restore --list, optionally encrypts with AES-256-CBC (.NET PBKDF2-SHA256),
    writes a SHA-256 checksum sidecar (.sha256), optionally executes an off-site upload
    command, and enforces retention on daily backups.
.EXAMPLE
    $env:PG_BACKUP_DATABASE_URL = "postgresql://postgres:PASS@127.0.0.1:5432/feedmill_erp?sslmode=require"
    .\tools\vps\windows\backup_db.ps1 -Tag daily -RetentionDays 14
#>
[CmdletBinding()]
param(
    [string]$BackupDir = $(if ($env:BACKUP_DIR) { $env:BACKUP_DIR } else { "C:\Backups\FeedMillERP" }),
    [string]$Tag = $(if ($env:BACKUP_TAG) { $env:BACKUP_TAG } else { "daily" }),
    [int]$RetentionDays = $(if ($env:RETENTION_DAYS) { [int]$env:RETENTION_DAYS } else { 14 }),
    [string]$PgBinDir = $(if ($env:PG_BIN_DIR) { $env:PG_BIN_DIR } else { "C:\Program Files\PostgreSQL\16\bin" })
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

function Resolve-PgTool {
    param([Parameter(Mandatory)][string]$Name)
    $cmd = Get-Command $Name -ErrorAction SilentlyContinue
    if ($cmd) { return $cmd.Source }
    $candidate = Join-Path $PgBinDir $Name
    if (Test-Path -LiteralPath $candidate) { return $candidate }
    throw "Required PostgreSQL tool '$Name' not found on PATH or in '$PgBinDir'. Install PostgreSQL 16 client tools or set PG_BIN_DIR."
}

function Protect-BackupFileAes256 {
    param(
        [Parameter(Mandatory)][string]$InputPath,
        [Parameter(Mandatory)][string]$OutputPath,
        [Parameter(Mandatory)][string]$Passphrase
    )
    $salt = New-Object byte[] 16
    $rng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
    $rng.GetBytes($salt)
    $rng.Dispose()

    $kdf = New-Object System.Security.Cryptography.Rfc2898DeriveBytes(
        $Passphrase,
        $salt,
        200000,
        [System.Security.Cryptography.HashAlgorithmName]::SHA256
    )
    $aes = [System.Security.Cryptography.Aes]::Create()
    $aes.KeySize = 256
    $aes.Mode = [System.Security.Cryptography.CipherMode]::CBC
    $aes.Padding = [System.Security.Cryptography.PaddingMode]::PKCS7
    $aes.Key = $kdf.GetBytes(32)
    $aes.GenerateIV()
    $kdf.Dispose()

    $outStream = [System.IO.File]::Open($OutputPath, [System.IO.FileMode]::Create, [System.IO.FileAccess]::Write)
    try {
        # Header: magic "FME1" (4B) + salt (16B) + IV (16B)
        $magic = [System.Text.Encoding]::ASCII.GetBytes("FME1")
        $outStream.Write($magic, 0, $magic.Length)
        $outStream.Write($salt, 0, $salt.Length)
        $outStream.Write($aes.IV, 0, $aes.IV.Length)

        $enc = $aes.CreateEncryptor()
        $cryptoStream = New-Object System.Security.Cryptography.CryptoStream(
            $outStream, $enc, [System.Security.Cryptography.CryptoStreamMode]::Write
        )
        $inStream = [System.IO.File]::OpenRead($InputPath)
        try {
            $inStream.CopyTo($cryptoStream)
            $cryptoStream.FlushFinalBlock()
        } finally {
            $inStream.Dispose()
            $cryptoStream.Dispose()
            $enc.Dispose()
        }
    } finally {
        $outStream.Dispose()
        $aes.Dispose()
    }
}

$dbUrl = $env:PG_BACKUP_DATABASE_URL
if ([string]::IsNullOrWhiteSpace($dbUrl)) {
    throw "PG_BACKUP_DATABASE_URL environment variable must be set."
}

$pgDump = Resolve-PgTool "pg_dump.exe"
$pgRestore = Resolve-PgTool "pg_restore.exe"

if (-not (Test-Path -LiteralPath $BackupDir)) {
    New-Item -ItemType Directory -Path $BackupDir -Force | Out-Null
}

$stamp = (Get-Date).ToUniversalTime().ToString("yyyyMMddTHHmmssZ")
$baseName = "feedmill_${Tag}_${stamp}"
$dumpFile = Join-Path $BackupDir "${baseName}.dump"

Write-Output "[$(Get-Date -Format o)] Starting PostgreSQL 16 backup (Tag=$Tag)..."
& $pgDump "--dbname=$dbUrl" "--format=custom" "--compress=9" "--no-owner" "--no-privileges" "--file=$dumpFile"
if ($LASTEXITCODE -ne 0) {
    throw "pg_dump failed with exit code $LASTEXITCODE"
}

# Verify archive readability
& $pgRestore "--list" $dumpFile | Out-Null
if ($LASTEXITCODE -ne 0) {
    throw "pg_restore --list integrity check failed with exit code $LASTEXITCODE"
}

$finalFile = $dumpFile
if (-not [string]::IsNullOrWhiteSpace($env:BACKUP_ENCRYPTION_PASSPHRASE)) {
    $encFile = "${dumpFile}.enc"
    Protect-BackupFileAes256 -InputPath $dumpFile -OutputPath $encFile -Passphrase $env:BACKUP_ENCRYPTION_PASSPHRASE
    Remove-Item -LiteralPath $dumpFile -Force
    $finalFile = $encFile
}

$hash = (Get-FileHash -LiteralPath $finalFile -Algorithm SHA256).Hash.ToLowerInvariant()
$sumFile = "${finalFile}.sha256"
Set-Content -LiteralPath $sumFile -Value "$hash  $(Split-Path -Leaf $finalFile)" -Encoding ASCII

$sizeMB = [Math]::Round((Get-Item -LiteralPath $finalFile).Length / 1MB, 2)
Write-Output "[$(Get-Date -Format o)] Backup verified: $finalFile (${sizeMB} MB, SHA256=$hash)"

if (-not [string]::IsNullOrWhiteSpace($env:OFFSITE_UPLOAD_CMD)) {
    Write-Output "[$(Get-Date -Format o)] Uploading off-site..."
    $upload1 = $env:OFFSITE_UPLOAD_CMD.Replace("{FILE}", $finalFile)
    Invoke-Expression $upload1
    if ($LASTEXITCODE -ne 0) { throw "Off-site upload of backup failed (exit $LASTEXITCODE)" }
    $upload2 = $env:OFFSITE_UPLOAD_CMD.Replace("{FILE}", $sumFile)
    Invoke-Expression $upload2
    if ($LASTEXITCODE -ne 0) { throw "Off-site upload of checksum failed (exit $LASTEXITCODE)" }
}

if ($Tag -eq "daily") {
    $cutoff = (Get-Date).AddDays(-$RetentionDays)
    Get-ChildItem -LiteralPath $BackupDir -Filter "feedmill_daily_*.dump*" -File |
        Where-Object { $_.LastWriteTime -lt $cutoff } |
        ForEach-Object {
            Write-Output "[$(Get-Date -Format o)] Removing expired daily backup: $($_.Name)"
            Remove-Item -LiteralPath $_.FullName -Force
        }
}

Write-Output "[$(Get-Date -Format o)] Backup completed successfully."
