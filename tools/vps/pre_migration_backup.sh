#!/usr/bin/env bash
# Feed Mill ERP SaaS — Safe Pre-Migration Backup + Alembic Upgrade Wrapper
#
# Usage on VPS before every release:
#   PG_BACKUP_DATABASE_URL="postgresql://postgres:PASS@127.0.0.1:5432/feedmill_erp" \
#   DATABASE_URL="postgresql+psycopg2://postgres:PASS@127.0.0.1:5432/feedmill_erp" \
#   ./tools/vps/pre_migration_backup.sh

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/../.." && pwd)"

: "${PG_BACKUP_DATABASE_URL:?PG_BACKUP_DATABASE_URL must be set}"
: "${DATABASE_URL:?DATABASE_URL must be set (migration role)}"

echo "[1/2] Taking mandatory pre-migration backup..."
BACKUP_TAG="pre-migration" "${SCRIPT_DIR}/backup_db.sh"

echo "[2/2] Running Alembic upgrade head..."
cd "${REPO_ROOT}/backend"
alembic -c migrations/alembic.ini upgrade head

echo "Pre-migration backup and schema upgrade completed."
