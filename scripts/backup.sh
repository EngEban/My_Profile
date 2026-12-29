#!/bin/sh
# Backup database + uploads with checksums and retention.
# Usage: BACKUP_ROOT=./backups BACKUP_RETENTION_DAYS=30 sh scripts/backup.sh [sqlite|docker]
# Optional encryption: BACKUP_PASSPHRASE=... (openssl AES-256; store passphrase separately!)
#
# Safety properties:
# - Fails with a nonzero exit if the database or uploads source is missing,
#   or if either artifact ends up missing/empty. It never reports success
#   for a partial or empty backup.
# - Retention pruning only deletes files matching portfolio-*/uploads-*
#   (including their .sha256/.hmac sidecars) inside BACKUP_ROOT, never
#   unrelated files that happen to live in the same directory.
# - openssl "enc" AES-256-CBC has no built-in MAC, so each encrypted
#   artifact also gets a .hmac sidecar (HMAC-SHA256 with a PBKDF2-derived
#   key) that scripts/restore.sh verifies when present. Older .enc backups
#   without a sidecar remain restorable, with a warning. Keep the .sha256
#   and .hmac sidecars next to the artifact they belong to.
set -eu
MODE="${1:-sqlite}"
case "$MODE" in
  sqlite|docker) ;;
  *) echo "backup: unknown mode '$MODE' (expected sqlite or docker)" >&2; exit 2 ;;
esac
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
BACKUP_ROOT="${BACKUP_ROOT:-$ROOT/backups}"
case "$BACKUP_ROOT" in
  /|"${HOME:-/nonexistent}")
    echo "backup: refusing to use '$BACKUP_ROOT' as BACKUP_ROOT" >&2; exit 2 ;;
esac
RETENTION="${BACKUP_RETENTION_DAYS:-30}"
case "$RETENTION" in
  ''|*[!0-9]*)
    echo "backup: BACKUP_RETENTION_DAYS must be a non-negative integer, got '$RETENTION'" >&2
    exit 2 ;;
esac
TS="$(date +%Y%m%d-%H%M%S)"
mkdir -p "$BACKUP_ROOT"
cd "$ROOT"

fail() { echo "backup: $*" >&2; exit 1; }
require_nonempty() {
  [ -s "$1" ] || { rm -f "$1"; fail "backup artifact missing or empty: $1"; }
}

if [ "$MODE" = "docker" ]; then
  DB_ARTIFACT="$BACKUP_ROOT/portfolio-$TS.dump"
  UPLOADS_ARTIFACT="$BACKUP_ROOT/uploads-$TS.tar.gz"
  docker compose exec -T db pg_dump -U portfolio -d portfolio -Fc > "$DB_ARTIFACT" \
    || { rm -f "$DB_ARTIFACT"; fail "pg_dump failed; is the Compose stack running?"; }
  require_nonempty "$DB_ARTIFACT"
  docker compose exec -T backend tar -czf - -C /app uploads > "$UPLOADS_ARTIFACT" \
    || { rm -f "$UPLOADS_ARTIFACT"; fail "uploads archive failed; is the backend container running?"; }
  require_nonempty "$UPLOADS_ARTIFACT"
else
  DB="${SQLITE_DB:-$ROOT/backend/portfolio.db}"
  UPLOADS_DIR="${UPLOADS_DIR:-$ROOT/backend/uploads}"
  [ -f "$DB" ] || fail "SQLite database not found: $DB (nothing was backed up)"
  [ -d "$UPLOADS_DIR" ] || fail "uploads directory not found: $UPLOADS_DIR (nothing was backed up)"
  [ "$(basename "$UPLOADS_DIR")" = "uploads" ] \
    || fail "UPLOADS_DIR must be a directory named 'uploads', got: $UPLOADS_DIR"
  DB_ARTIFACT="$BACKUP_ROOT/portfolio-$TS.sqlite3"
  UPLOADS_ARTIFACT="$BACKUP_ROOT/uploads-$TS.tar.gz"
  python3 -c 'import sqlite3,sys; s=sqlite3.connect(sys.argv[1]); d=sqlite3.connect(sys.argv[2]); s.backup(d); d.close(); s.close()' \
    "$DB" "$DB_ARTIFACT" || { rm -f "$DB_ARTIFACT"; fail "SQLite backup failed for $DB"; }
  require_nonempty "$DB_ARTIFACT"
  tar -czf "$UPLOADS_ARTIFACT" -C "$(dirname "$UPLOADS_DIR")" uploads \
    || { rm -f "$UPLOADS_ARTIFACT"; fail "uploads archive failed for $UPLOADS_DIR"; }
  require_nonempty "$UPLOADS_ARTIFACT"
fi

if [ -n "${BACKUP_PASSPHRASE:-}" ]; then
  command -v openssl >/dev/null 2>&1 || fail "BACKUP_PASSPHRASE is set but openssl is not installed"
  command -v python3 >/dev/null 2>&1 || fail "BACKUP_PASSPHRASE is set but python3 is not installed (needed for the .hmac sidecar)"
fi

for f in "$DB_ARTIFACT" "$UPLOADS_ARTIFACT"; do
  if [ -n "${BACKUP_PASSPHRASE:-}" ]; then
    openssl enc -aes-256-cbc -salt -pbkdf2 -pass env:BACKUP_PASSPHRASE -in "$f" -out "$f.enc" \
      || { rm -f "$f.enc"; fail "encryption failed for $f"; }
    require_nonempty "$f.enc"
    rm -f "$f"
    f="$f.enc"
    # Authenticate the ciphertext: HMAC-SHA256 keyed by a PBKDF2-derived key
    # (passphrase read from the environment, never passed as an argument).
    python3 - "$f" "$f.hmac" <<'PY' || fail "writing HMAC sidecar failed for $f"
import hashlib, hmac, os, sys
path, sidecar = sys.argv[1], sys.argv[2]
salt = os.urandom(16)
iterations = 200_000
key = hashlib.pbkdf2_hmac("sha256", os.environ["BACKUP_PASSPHRASE"].encode(), salt, iterations)
mac = hmac.new(key, digestmod=hashlib.sha256)
with open(path, "rb") as fh:
    for chunk in iter(lambda: fh.read(1024 * 1024), b""):
        mac.update(chunk)
with open(sidecar, "w", encoding="ascii") as fh:
    fh.write(f"pbkdf2-sha256${iterations}${salt.hex()}${mac.hexdigest()}\n")
os.chmod(sidecar, 0o600)
PY
  fi
  (cd "$BACKUP_ROOT" && sha256sum "$(basename "$f")" > "$(basename "$f").sha256")
  echo "backup: $f"
done

# Retention: only this tool's own artifacts and sidecars, only in BACKUP_ROOT.
find "$BACKUP_ROOT" -maxdepth 1 -type f \
  \( -name 'portfolio-*' -o -name 'uploads-*' \) -mtime +"$RETENTION" -delete
echo "Backup complete in $BACKUP_ROOT (retention ${RETENTION}d). Copy it off-device."
