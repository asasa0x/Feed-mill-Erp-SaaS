<#
.SYNOPSIS
    Feed Mill ERP SaaS — Verified PostgreSQL 16 Restore Script for Windows Server VPS.
.DESCRIPTION
    Verifies SHA-256 checksum, decrypts .dump.enc if encrypted via backup_db.ps1,
    requires explicit -ConfirmTarget safety switch, restores via pg_restore.exe,
    and verifies tables, FORCE RLS, and policy counts via psql.exe.
.EXAMPLE
    $env:PG_RESTORE_DATABASE_URL = "postgresql://postgres:PASS@127.0.0.1:5432/feedmill_restore_test"
    .\tools\vps\windows\restore_db.ps1 -BackupFile "C:\Backups\FeedMillERP\feedmill_daily_20261210T020000Z.dump" -ConfirmTarget
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory)][string]$BackupFile,
    [switch]$ConfirmTarget,
    [string]$PgBinDir = $(if ($env:PG_BIN_DIR) { $env:PG_BIN_DIR } else { "C:\Program Files\PostgreSQL\16\bin" })
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

if (-not $ConfirmTarget) {
    throw "Refusing to restore without explicit -ConfirmTarget switch. Verify PG_RESTORE_DATABASE_URL points to the intended target database."
}

$dbUrl = $env:PG_RESTORE_DATABASE_URL
if ([string]::IsNullOrWhiteSpace($dbUrl)) {
    throw "PG_RESTORE_DATABASE_URL environment variable must be set."
}
if (-not (Test-Path -LiteralPath $BackupFile)) {
    throw "Backup file not found: $BackupFile"
}

function Resolve-PgTool {
    param([Parameter(Mandatory)][string]$Name)
    $cmd = Get-Command $Name -ErrorAction SilentlyContinue
    if ($cmd) { return $cmd.Source }
    $candidate = Join-Path $PgBinDir $Name
    if (Test-Path -LiteralPath $candidate) { return $candidate }
    throw "Required PostgreSQL tool '$Name' not found on PATH or in '$PgBinDir'."
}

function Unprotect-BackupFileAes256 {
    param(
        [Parameter(Mandatory)][string]$InputPath,
        [Parameter(Mandatory)][string]$OutputPath,
        [Parameter(Mandatory)][string]$Passphrase
    )
    $inStream = [System.IO.File]::OpenRead($InputPath)
    try {
        $magic = New-Object byte[] 4
        if ($inStream.Read($magic, 0, 4) -ne 4 -or [System.Text.Encoding]::ASCII.GetString($magic) -ne "FME1") {
            throw "Invalid encrypted backup header (expected FME1)."
        }
        $salt = New-Object byte[] 16
        $iv = New-Object byte[] 16
        if ($inStream.Read($salt, 0, 16) -ne 16 -or $inStream.Read($iv, 0, 16) -ne 16) {
            throw "Truncated encrypted backup header."
        }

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
        $aes.IV = $iv
        $kdf.Dispose()

        $dec = $aes.CreateDecryptor()
        $cryptoStream = New-Object System.Security.Cryptography.CryptoStream(
            $inStream, $dec, [System.Security.Cryptography.CryptoStreamMode]::Read
        )
        $outStream = [System.IO.File]::Open($OutputPath, [System.IO.FileMode]::Create, [System.IO.FileAccess]::Write)
        try {
            $cryptoStream.CopyTo($outStream)
        } finally {
            $outStream.Dispose()
            $cryptoStream.Dispose()
            $dec.Dispose()
            $aes.Dispose()
        }
    } finally {
        $inStream.Dispose()
    }
}

$pgRestore = Resolve-PgTool "pg_restore.exe"
$psql = Resolve-PgTool "psql.exe"

# 1. Verify SHA-256 checksum if sidecar exists
$sumFile = "${BackupFile}.sha256"
if (Test-Path -LiteralPath $sumFile) {
    Write-Output "[1/4] Verifying SHA-256 checksum..."
    $expected = ((Get-Content -LiteralPath $sumFile -First 1) -split '\s+')[0].Trim().ToLowerInvariant()
    $actual = (Get-FileHash -LiteralPath $BackupFile -Algorithm SHA256).Hash.ToLowerInvariant()
    if ($expected -ne $actual) {
        throw "SHA-256 checksum mismatch! Expected $expected, got $actual"
    }
    Write-Output "[PASS] SHA-256 checksum verified: $actual"
}

$workDump = $BackupFile
$tmpDump = $null
try {
    if ($BackupFile.EndsWith(".enc", [System.StringComparison]::OrdinalIgnoreCase)) {
        if ([string]::IsNullOrWhiteSpace($env:BACKUP_ENCRYPTION_PASSPHRASE)) {
            throw "BACKUP_ENCRYPTION_PASSPHRASE must be set to decrypt .enc backup."
        }
        Write-Output "[2/4] Decrypting AES-256 backup archive..."
        $tmpDump = Join-Path ([System.IO.Path]::GetTempPath()) ("feedmill_restore_" + [Guid]::NewGuid().ToString("N") + ".dump")
        Unprotect-BackupFileAes256 -InputPath $BackupFile -OutputPath $tmpDump -Passphrase $env:BACKUP_ENCRYPTION_PASSPHRASE
        $workDump = $tmpDump
    }

    Write-Output "[3/4] Restoring schema and data via pg_restore.exe..."
    & $pgRestore "--dbname=$dbUrl" "--clean" "--if-exists" "--no-owner" "--no-privileges" "--exit-on-error" $workDump
    if ($LASTEXITCODE -ne 0) {
        throw "pg_restore failed with exit code $LASTEXITCODE"
    }

    Write-Output "[4/4] Verifying restored tables, FORCE RLS, and policies..."
    $verifySql = @"
SELECT
    (SELECT COUNT(*) FROM pg_tables WHERE schemaname = 'public') AS total_tables,
    (SELECT COUNT(*) FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
      WHERE n.nspname = 'public' AND c.relkind = 'r' AND c.relforcerowsecurity) AS force_rls_tables,
    (SELECT COUNT(*) FROM pg_policies WHERE schemaname = 'public') AS rls_policies,
    (SELECT COUNT(*) FROM organizations) AS organizations,
    (SELECT COUNT(*) FROM user_profiles) AS users;
"@
    & $psql $dbUrl -v "ON_ERROR_STOP=1" -c $verifySql
    if ($LASTEXITCODE -ne 0) {
        throw "Post-restore verification query failed with exit code $LASTEXITCODE"
    }

    Write-Output "Restore completed and verified. Run database\vps\00_create_runtime_role.sql if restoring onto a brand-new server."
} finally {
    if ($tmpDump -and (Test-Path -LiteralPath $tmpDump)) {
        Remove-Item -LiteralPath $tmpDump -Force -ErrorAction SilentlyContinue
    }
}
