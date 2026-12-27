#!/bin/sh
# Restore a backup made by scripts/backup.sh. Verifies checksum first.
# Usage: sh scripts/restore.sh <db-backup-file> <uploads-archive> [sqlite|docker]
set -eu
DB_FILE="${1:?database backup file required}"
UPLOADS="${2:?uploads archive required}"
MODE="${3:-sqlite}"
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
for f in "$DB_FILE" "$UPLOADS"; do
  if [ -f "$f.sha256" ]; then (cd "$(dirname "$f")" && sha256sum -c "$(basename "$f").sha256"); fi
done
decrypt() {
  case "$1" in
    *.enc) openssl enc -d -aes-256-cbc -pbkdf2 -pass env:BACKUP_PASSPHRASE -in "$1" -out "${1%.enc}"; echo "${1%.enc}" ;;
    *) echo "$1" ;;
  esac
}
DB_FILE="$(decrypt "$DB_FILE")"; UPLOADS="$(decrypt "$UPLOADS")"
cd "$ROOT"
if [ "$MODE" = "docker" ]; then
  docker compose exec -T db pg_restore -U portfolio -d portfolio --clean --if-exists < "$DB_FILE"
  docker compose exec -T backend tar -xzf - -C /app < "$UPLOADS"
else
  cp "$DB_FILE" "${SQLITE_DB:-$ROOT/backend/portfolio.db}"
  tar -xzf "$UPLOADS" -C "$ROOT/backend"
fi
echo "Restore complete. Run migrations (alembic upgrade head) and verify /health."
