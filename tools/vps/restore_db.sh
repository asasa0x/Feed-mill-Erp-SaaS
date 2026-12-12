#!/usr/bin/env bash
# Feed Mill ERP SaaS — Verified PostgreSQL Restore Script for Linux VPS
#
# Usage:
#   PG_RESTORE_DATABASE_URL="postgresql://postgres:PASS@127.0.0.1:5432/feedmill_restore_test" \
#   ./tools/vps/restore_db.sh /var/backups/feedmill_erp/feedmill_daily_YYYYMMDDTHHMMSSZ.dump --confirm-target
#
# If the backup is encrypted (.dump.enc), export BACKUP_ENCRYPTION_PASSPHRASE first.

set -euo pipefail

if [[ $# -lt 2 || "${2}" != "--confirm-target" ]]; then
  echo "Usage: $0 <backup_file.dump|backup_file.dump.enc> --confirm-target" >&2
  echo "Refusing to restore without explicit --confirm-target flag." >&2
  exit 1
fi

BACKUP_FILE="$1"
: "${PG_RESTORE_DATABASE_URL:?PG_RESTORE_DATABASE_URL must be set}"

if [[ ! -f "${BACKUP_FILE}" ]]; then
  echo "Backup file not found: ${BACKUP_FILE}" >&2
  exit 1
fi

# Verify SHA-256 checksum if sidecar exists
if [[ -f "${BACKUP_FILE}.sha256" ]]; then
  echo "[1/4] Verifying SHA-256 checksum..."
  sha256sum -c "${BACKUP_FILE}.sha256"
fi

WORK_DUMP="${BACKUP_FILE}"
TMP_DUMP=""
cleanup() {
  if [[ -n "${TMP_DUMP}" && -f "${TMP_DUMP}" ]]; then
    rm -f "${TMP_DUMP}"
  fi
}
trap cleanup EXIT

if [[ "${BACKUP_FILE}" == *.enc ]]; then
  : "${BACKUP_ENCRYPTION_PASSPHRASE:?BACKUP_ENCRYPTION_PASSPHRASE must be set to decrypt .enc backup}"
  TMP_DUMP="$(mktemp /tmp/feedmill_restore_XXXXXX.dump)"
  chmod 600 "${TMP_DUMP}"
  echo "[2/4] Decrypting backup archive..."
  openssl enc -d -aes-256-cbc -pbkdf2 -iter 200000 \
    -in "${BACKUP_FILE}" \
    -out "${TMP_DUMP}" \
    -pass env:BACKUP_ENCRYPTION_PASSPHRASE
  WORK_DUMP="${TMP_DUMP}"
fi

echo "[3/4] Restoring schema & data via pg_restore..."
pg_restore \
  --dbname="${PG_RESTORE_DATABASE_URL}" \
  --clean \
  --if-exists \
  --no-owner \
  --no-privileges \
  --exit-on-error \
  "${WORK_DUMP}"

echo "[4/4] Verifying restored tables, FORCE RLS, and policies..."
psql "${PG_RESTORE_DATABASE_URL}" -v ON_ERROR_STOP=1 -c "
  SELECT
    (SELECT COUNT(*) FROM pg_tables WHERE schemaname = 'public') AS total_tables,
    (SELECT COUNT(*) FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
      WHERE n.nspname = 'public' AND c.relkind = 'r' AND c.relforcerowsecurity) AS force_rls_tables,
    (SELECT COUNT(*) FROM pg_policies WHERE schemaname = 'public') AS rls_policies,
    (SELECT COUNT(*) FROM organizations) AS organizations,
    (SELECT COUNT(*) FROM user_profiles) AS users;
"

echo "Restore completed and verified. Re-run database/vps/00_create_runtime_role.sql if restoring onto a brand-new server."
