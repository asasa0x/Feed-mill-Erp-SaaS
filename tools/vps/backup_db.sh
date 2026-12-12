#!/usr/bin/env bash
# Feed Mill ERP SaaS — Automated PostgreSQL Backup Script for Linux VPS
#
# Required env vars:
#   PG_BACKUP_DATABASE_URL  (e.g. postgresql://postgres:PASS@127.0.0.1:5432/feedmill_erp?sslmode=require)
# Optional env vars:
#   BACKUP_DIR                    (default: /var/backups/feedmill_erp)
#   BACKUP_TAG                    (default: daily)
#   RETENTION_DAYS                (default: 14)
#   BACKUP_ENCRYPTION_PASSPHRASE  (optional: if set, encrypts dump with AES-256-CBC via openssl)
#   OFFSITE_UPLOAD_CMD            (optional: e.g. "rclone copy {FILE} remote:feedmill-backups/")
#
# Example daily cron (2:00 AM UTC):
#   0 2 * * * /usr/bin/env bash /opt/feedmill-erp/tools/vps/backup_db.sh >> /var/log/feedmill-backup.log 2>&1

set -euo pipefail

: "${PG_BACKUP_DATABASE_URL:?PG_BACKUP_DATABASE_URL must be set}"
BACKUP_DIR="${BACKUP_DIR:-/var/backups/feedmill_erp}"
BACKUP_TAG="${BACKUP_TAG:-daily}"
RETENTION_DAYS="${RETENTION_DAYS:-14}"

mkdir -p "${BACKUP_DIR}"
chmod 700 "${BACKUP_DIR}"

STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
BASE_NAME="feedmill_${BACKUP_TAG}_${STAMP}"
DUMP_FILE="${BACKUP_DIR}/${BASE_NAME}.dump"

echo "[$(date -u +%FT%TZ)] Starting PostgreSQL backup (${BACKUP_TAG})..."
pg_dump \
  --dbname="${PG_BACKUP_DATABASE_URL}" \
  --format=custom \
  --compress=9 \
  --no-owner \
  --no-privileges \
  --file="${DUMP_FILE}"

# Verify archive readability before accepting backup
pg_restore --list "${DUMP_FILE}" > /dev/null

FINAL_FILE="${DUMP_FILE}"
if [[ -n "${BACKUP_ENCRYPTION_PASSPHRASE:-}" ]]; then
  ENC_FILE="${DUMP_FILE}.enc"
  openssl enc -aes-256-cbc -pbkdf2 -iter 200000 -salt \
    -in "${DUMP_FILE}" \
    -out "${ENC_FILE}" \
    -pass env:BACKUP_ENCRYPTION_PASSPHRASE
  rm -f "${DUMP_FILE}"
  FINAL_FILE="${ENC_FILE}"
fi

chmod 600 "${FINAL_FILE}"
sha256sum "${FINAL_FILE}" > "${FINAL_FILE}.sha256"
chmod 600 "${FINAL_FILE}.sha256"

echo "[$(date -u +%FT%TZ)] Backup verified: ${FINAL_FILE} ($(du -h "${FINAL_FILE}" | cut -f1))"

if [[ -n "${OFFSITE_UPLOAD_CMD:-}" ]]; then
  UPLOAD_CMD="${OFFSITE_UPLOAD_CMD//\{FILE\}/${FINAL_FILE}}"
  echo "[$(date -u +%FT%TZ)] Uploading off-site..."
  eval "${UPLOAD_CMD}"
  UPLOAD_SUM="${OFFSITE_UPLOAD_CMD//\{FILE\}/${FINAL_FILE}.sha256}"
  eval "${UPLOAD_SUM}"
fi

# Enforce local retention policy (only for daily backups; preserve pre-migration snapshots)
if [[ "${BACKUP_TAG}" == "daily" ]]; then
  find "${BACKUP_DIR}" -maxdepth 1 -type f \( -name "feedmill_daily_*.dump*" \) -mtime +"${RETENTION_DAYS}" -delete
fi

echo "[$(date -u +%FT%TZ)] Backup completed successfully."
