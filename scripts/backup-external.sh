#!/bin/sh
# Scheduled off-device backup: run local backup, then copy the newest
# artifacts to an external destination with rclone.
# Required operator configuration (no secrets in this repo):
#   BACKUP_RCLONE_REMOTE   e.g. "myremote:portfolio-backups" (rclone config holds credentials)
# Optional: BACKUP_MODE=docker|sqlite (default docker), BACKUP_PASSPHRASE for encryption.
# Schedule with the systemd timer in scripts/systemd/ or cron (see docs/OPERATIONS.md).
set -eu
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
MODE="${BACKUP_MODE:-docker}"
if [ -z "${BACKUP_RCLONE_REMOTE:-}" ]; then
  echo "BACKUP_RCLONE_REMOTE is not set; configure an rclone remote first (see docs/OPERATIONS.md)." >&2
  exit 2
fi
command -v rclone >/dev/null 2>&1 || { echo "rclone is not installed." >&2; exit 2; }
BACKUP_ROOT="${BACKUP_ROOT:-$ROOT/backups}"
sh "$ROOT/scripts/backup.sh" "$MODE"
# Copy only today's artifacts plus checksums; rclone verifies transfers.
rclone copy "$BACKUP_ROOT" "$BACKUP_RCLONE_REMOTE" \
  --include "portfolio-*" --include "uploads-*" --max-age 2d --checksum
echo "External backup copied to $BACKUP_RCLONE_REMOTE"
