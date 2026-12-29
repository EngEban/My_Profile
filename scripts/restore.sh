#!/bin/sh
# Restore a backup made by scripts/backup.sh.
# Usage: sh scripts/restore.sh [--yes] <db-backup-file> <uploads-archive> [sqlite|docker]
#
# Restore is destructive, so it is deliberately hard to run by accident:
# - The .sha256 checksum sidecar is REQUIRED for both files and verified
#   before anything is touched. Keep the original filenames; the checksum
#   file records the name it was created for.
# - Encrypted (.enc) artifacts need BACKUP_PASSPHRASE. When a .hmac sidecar
#   is present it is verified before decryption (AES-256-CBC alone has no
#   MAC); legacy .enc files without one restore with a warning.
# - Decrypted plaintext only ever exists in a private temp directory that
#   is deleted on exit, success or failure.
# - The uploads archive is inspected before extraction: every entry must be
#   under uploads/, with no absolute paths, no ".." components and no
#   symlink/hardlink entries.
# - Interactive confirmation is required: type "restore" at the prompt.
#   For automation pass --yes (or set RESTORE_YES=1) explicitly.
# - docker mode stops the backend container first and restarts it only
#   after a successful restore. sqlite mode cannot stop your local backend
#   for you: stop it yourself before confirming.
# - RESTORE_TARGET_DIR overrides the sqlite restore directory (default
#   backend/), e.g. to test a restore into a disposable staging copy.
set -eu

YES=0
[ "${RESTORE_YES:-}" = "1" ] && YES=1
while [ $# -gt 0 ]; do
  case "$1" in
    --yes) YES=1; shift ;;
    --) shift; break ;;
    -*) echo "restore: unknown option '$1'" >&2; exit 2 ;;
    *) break ;;
  esac
done
[ $# -ge 2 ] && [ $# -le 3 ] || {
  echo "usage: sh scripts/restore.sh [--yes] <db-backup-file> <uploads-archive> [sqlite|docker]" >&2
  exit 2
}
DB_FILE="$1"
UPLOADS="$2"
MODE="${3:-sqlite}"
case "$MODE" in
  sqlite|docker) ;;
  *) echo "restore: unknown mode '$MODE' (expected sqlite or docker)" >&2; exit 2 ;;
esac
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
TARGET_DIR="${RESTORE_TARGET_DIR:-$ROOT/backend}"
SQLITE_TARGET="${SQLITE_DB:-$TARGET_DIR/portfolio.db}"

fail() { echo "restore: $*" >&2; exit 1; }

# --- Verify inputs before touching anything -------------------------------
for f in "$DB_FILE" "$UPLOADS"; do
  [ -f "$f" ] || fail "backup file not found: $f"
  [ -s "$f" ] || fail "backup file is empty: $f"
  [ -f "$f.sha256" ] \
    || fail "checksum file missing: $f.sha256 (refusing to restore an unverified backup)"
  (cd "$(dirname "$f")" && sha256sum -c "$(basename "$f").sha256" >/dev/null) \
    || fail "checksum mismatch for $f (file is corrupt or was renamed)"
  echo "restore: checksum OK for $f"
  case "$f" in
    *.enc)
      [ -n "${BACKUP_PASSPHRASE:-}" ] \
        || fail "$f is encrypted but BACKUP_PASSPHRASE is not set"
      if [ -f "$f.hmac" ]; then
        python3 - "$f" "$f.hmac" <<'PY' || fail "HMAC verification failed for $f (wrong passphrase or tampered backup)"
import hashlib, hmac, os, sys
path, sidecar = sys.argv[1], sys.argv[2]
scheme, iterations, salt_hex, expected = open(sidecar, encoding="ascii").read().strip().split("$")
assert scheme == "pbkdf2-sha256", scheme
key = hashlib.pbkdf2_hmac(
    "sha256", os.environ["BACKUP_PASSPHRASE"].encode(), bytes.fromhex(salt_hex), int(iterations)
)
mac = hmac.new(key, digestmod=hashlib.sha256)
with open(path, "rb") as fh:
    for chunk in iter(lambda: fh.read(1024 * 1024), b""):
        mac.update(chunk)
sys.exit(0 if hmac.compare_digest(mac.hexdigest(), expected) else 1)
PY
        echo "restore: HMAC OK for $f"
      else
        echo "restore: WARNING: $f has no .hmac sidecar (legacy backup);" >&2
        echo "restore: AES-CBC without a MAC cannot prove the ciphertext was not tampered with." >&2
      fi
      ;;
  esac
done

# --- Stage plaintext in a private temp dir, always cleaned up -------------
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT INT TERM
chmod 700 "$WORK"
stage() {
  case "$1" in
    *.enc)
      openssl enc -d -aes-256-cbc -pbkdf2 -pass env:BACKUP_PASSPHRASE -in "$1" -out "$2" \
        || fail "decryption failed for $1 (wrong BACKUP_PASSPHRASE?)"
      ;;
    *) cp "$1" "$2" ;;
  esac
  [ -s "$2" ] || fail "staged restore file is empty for $1"
}
stage "$DB_FILE" "$WORK/db.restore"
stage "$UPLOADS" "$WORK/uploads.restore.tar.gz"

# --- Inspect the uploads archive before extracting anything ---------------
tar -tzf "$WORK/uploads.restore.tar.gz" > "$WORK/entries.txt" \
  || fail "uploads archive is not a readable .tar.gz: $UPLOADS"
[ -s "$WORK/entries.txt" ] || fail "uploads archive is empty: $UPLOADS"
while IFS= read -r entry; do
  case "/$entry/" in
    */../*) fail "unsafe path in uploads archive: $entry" ;;
  esac
  case "$entry" in
    uploads|uploads/|uploads/*) ;;
    *) fail "unexpected path in uploads archive (must be under uploads/): $entry" ;;
  esac
done < "$WORK/entries.txt"
tar -tvzf "$WORK/uploads.restore.tar.gz" > "$WORK/entries-verbose.txt" \
  || fail "could not inspect uploads archive: $UPLOADS"
while IFS= read -r line; do
  case "$line" in
    l*|h*) fail "symlink/hardlink entry in uploads archive is not allowed: $line" ;;
  esac
done < "$WORK/entries-verbose.txt"

# --- Confirm the destructive step ------------------------------------------
echo "restore: mode=$MODE"
echo "restore: database backup: $DB_FILE"
echo "restore: uploads archive: $UPLOADS"
if [ "$MODE" = "docker" ]; then
  echo "restore: this OVERWRITES the Compose database (pg_restore --clean) and the"
  echo "restore: backend uploads volume. The backend container will be stopped first"
  echo "restore: and restarted only after a successful restore."
else
  echo "restore: this OVERWRITES $SQLITE_TARGET (plus its -wal/-shm sidecars) and"
  echo "restore: extracts uploads into $TARGET_DIR/uploads (existing files that are"
  echo "restore: not in the archive are left in place). Stop the local backend first."
fi
if [ "$YES" != "1" ]; then
  [ -t 0 ] || fail "stdin is not a terminal; re-run interactively, or pass --yes (or RESTORE_YES=1) to confirm non-interactively"
  printf 'Type "restore" to continue: '
  read -r answer || fail "aborted (nothing was changed)"
  [ "$answer" = "restore" ] || fail "aborted (nothing was changed)"
fi

# --- Restore ----------------------------------------------------------------
cd "$ROOT"
if [ "$MODE" = "docker" ]; then
  docker compose stop backend \
    || fail "could not stop the backend container; nothing was restored"
  if ! docker compose exec -T db pg_restore -U portfolio -d portfolio --clean --if-exists \
      < "$WORK/db.restore"; then
    echo "restore: pg_restore failed. The backend container is left STOPPED on purpose;" >&2
    echo "restore: inspect the database, then start it with: docker compose start backend" >&2
    exit 1
  fi
  # Backend is stopped, so extract via a one-off container sharing the volume.
  if ! docker compose run --rm -T --no-deps --entrypoint tar backend \
      -xzf - -C /app < "$WORK/uploads.restore.tar.gz"; then
    echo "restore: uploads extraction failed. The backend container is left STOPPED;" >&2
    echo "restore: inspect the uploads volume, then start it with: docker compose start backend" >&2
    exit 1
  fi
  docker compose start backend \
    || fail "restore finished but the backend container failed to start; check: docker compose ps"
else
  mkdir -p "$(dirname "$SQLITE_TARGET")" "$TARGET_DIR"
  cp "$WORK/db.restore" "$SQLITE_TARGET"
  rm -f "$SQLITE_TARGET-wal" "$SQLITE_TARGET-shm"
  tar -xzf "$WORK/uploads.restore.tar.gz" -C "$TARGET_DIR"
fi
echo "Restore complete. Run migrations (alembic upgrade head) and verify /health."
