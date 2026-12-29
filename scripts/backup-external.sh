#!/bin/sh
# Scheduled off-device backup: run local backup, then copy the newest
# artifacts to an external destination with rclone.
# Required operator configuration (no secrets in this repo):
#   BACKUP_RCLONE_REMOTE   e.g. "myremote:portfolio-backups" (rclone config holds credentials)
# Optional: BACKUP_MODE=docker|sqlite (default docker), BACKUP_PASSPHRASE for encryption.
# Schedule with the systemd timer in scripts/systemd/ or cron (see docs/OPERATIONS.md).
#
# Fails nonzero if the local backup fails (scripts/backup.sh already fails
# loudly on missing/empty artifacts) or if there are no recent artifacts to
# copy, so a scheduled run never reports success for an empty backup.
set -eu
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
MODE="${BACKUP_MODE:-docker}"
case "$MODE" in
  sqlite|docker) ;;
  *) echo "backup-external: unknown BACKUP_MODE '$MODE' (expected sqlite or docker)" >&2; exit 2 ;;
esac
if [ -z "${BACKUP_RCLONE_REMOTE:-}" ]; then
  echo "BACKUP_RCLONE_REMOTE is not set; configure an rclone remote first (see docs/OPERATIONS.md)." >&2
  exit 2
fi
command -v rclone >/dev/null 2>&1 || { echo "rclone is not installed." >&2; exit 2; }
BACKUP_ROOT="${BACKUP_ROOT:-$ROOT/backups}"
sh "$ROOT/scripts/backup.sh" "$MODE"
recent="$(find "$BACKUP_ROOT" -maxdepth 1 -type f \
  \( -name 'portfolio-*' -o -name 'uploads-*' \) -mmin -2880 | head -n 1)"
if [ -z "$recent" ]; then
  echo "backup-external: no recent backup artifacts in $BACKUP_ROOT; refusing to report success." >&2
  exit 1
fi
# Copy only recent artifacts plus their .sha256/.hmac sidecars (the include
# patterns match sidecars too); rclone verifies transfers with --checksum.
rclone copy "$BACKUP_ROOT" "$BACKUP_RCLONE_REMOTE" \
  --include "portfolio-*" --include "uploads-*" --max-age 2d --checksum
echo "External backup copied to $BACKUP_RCLONE_REMOTE"
