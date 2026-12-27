#!/bin/sh
# Backup database + uploads with checksums and retention.
# Usage: BACKUP_ROOT=./backups BACKUP_RETENTION_DAYS=30 sh scripts/backup.sh [sqlite|docker]
# Optional encryption: BACKUP_PASSPHRASE=... (openssl AES-256; store passphrase separately!)
set -eu
MODE="${1:-sqlite}"
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
BACKUP_ROOT="${BACKUP_ROOT:-$ROOT/backups}"
RETENTION="${BACKUP_RETENTION_DAYS:-30}"
TS="$(date +%Y%m%d-%H%M%S)"
mkdir -p "$BACKUP_ROOT"
cd "$ROOT"
if [ "$MODE" = "docker" ]; then
  docker compose exec -T db pg_dump -U portfolio -d portfolio -Fc > "$BACKUP_ROOT/portfolio-$TS.dump"
  docker compose exec -T backend tar -czf - -C /app uploads > "$BACKUP_ROOT/uploads-$TS.tar.gz"
else
  DB="${SQLITE_DB:-$ROOT/backend/portfolio.db}"
  [ -f "$DB" ] && python3 -c 'import sqlite3,sys; s=sqlite3.connect(sys.argv[1]); d=sqlite3.connect(sys.argv[2]); s.backup(d); d.close(); s.close()' "$DB" "$BACKUP_ROOT/portfolio-$TS.sqlite3"
  [ -d "$ROOT/backend/uploads" ] && tar -czf "$BACKUP_ROOT/uploads-$TS.tar.gz" -C "$ROOT/backend" uploads
fi
for f in "$BACKUP_ROOT"/*-"$TS".*; do
  [ -f "$f" ] || continue
  if [ -n "${BACKUP_PASSPHRASE:-}" ]; then
    openssl enc -aes-256-cbc -salt -pbkdf2 -pass env:BACKUP_PASSPHRASE -in "$f" -out "$f.enc"
    rm -f "$f"; f="$f.enc"
  fi
  (cd "$BACKUP_ROOT" && sha256sum "$(basename "$f")" > "$(basename "$f").sha256")
done
find "$BACKUP_ROOT" -type f -mtime +"$RETENTION" -delete
echo "Backup complete in $BACKUP_ROOT (retention ${RETENTION}d). Copy it off-device."
