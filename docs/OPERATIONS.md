# Operations

## Deployment checklist
- Set a unique `SECRET_KEY` (>=32 chars), `ENVIRONMENT=production`, `COOKIE_SECURE=true`,
  an https `PUBLIC_SITE_URL`, and explicit `CORS_ORIGINS`. The API refuses to start otherwise.
- TLS/HSTS: terminate TLS at your reverse proxy and send
  `Strict-Transport-Security: max-age=31536000; includeSubDomains` there (the API also sends it
  in staging/production). Nginx sends a CSP for the SPA.
- Trusted proxy: the backend only trusts `X-Forwarded-For` from `TRUSTED_PROXY_IPS`
  (default loopback). In Docker Compose, set it to the frontend container network if you
  expose the backend only through Nginx; Nginx overwrites `X-Forwarded-For` with `$remote_addr`.
- Bootstrap admin: `ADMIN_EMAIL`/`ADMIN_PASSWORD` are used only when no admin exists.
  Remove them from the environment immediately after first login.
- API docs (`/docs`, `/openapi.json`) are disabled outside development/test.
- `/health` is intentionally minimal; check logs for details.

## Backup and restore
- `sh scripts/backup.sh docker` (or `sqlite` locally) writes DB + uploads with SHA-256
  checksums, optional `BACKUP_PASSPHRASE` encryption, and retention pruning.
- Schedule it (cron/systemd timer), copy backups off-device, and test
  `sh scripts/restore.sh <db> <uploads> docker` on a disposable stack regularly.
- Backups contain password hashes and contact-message PII: encrypt and restrict access.
- Contact messages and activity logs are pruned at startup after
  `CONTACT_RETENTION_DAYS` / `ACTIVITY_RETENTION_DAYS` (default 365).

## Dependencies
- Frontend: `npm ci` from `package-lock.json`. Backend production image installs
  `requirements.lock.txt`; dev/test tools live in `requirements-dev.txt`.
- Update locks deliberately, run CI, and review `npm audit` output.

## MFA, email notifications, revisions
- Arabic operator setup guide: `docs/SETUP_MFA_SMTP_BACKUP_AR.md` (MFA, SMTP,
  scheduled rclone backup, launch checklist).
- Admin MFA (TOTP): `POST /api/v1/auth/mfa/setup` then `/mfa/enable` with a code
  from an authenticator app; login then requires `totp_code`. The secret is stored
  encrypted with a key derived from `SECRET_KEY`, so rotating `SECRET_KEY`
  requires re-enrolling MFA. Disable via `/mfa/disable` (password + code).
- Contact email notification: set `SMTP_HOST` and `NOTIFY_EMAIL_TO` (plus
  username/password/from/TLS as your provider requires). Disabled by default;
  failures are logged and never block message intake.
- Content deletes are soft deletes with revision snapshots:
  `POST /admin/{resource}/{id}/restore`, `GET /admin/revisions?entity_type=&entity_id=`,
  `POST /admin/revisions/{id}/restore`.

## Scheduled external backup
1. Install `rclone` and configure a remote (`rclone config`) — credentials live
   in rclone's config on the server, never in this repository.
2. Create `/etc/portfolio-backup.env` with `BACKUP_RCLONE_REMOTE=<remote>:<path>`
   and preferably `BACKUP_PASSPHRASE=...` (stored separately from the backups).
3. Install `scripts/systemd/portfolio-backup.{service,timer}` (adjust paths),
   then `systemctl enable --now portfolio-backup.timer`.
   Cron alternative: `15 3 * * * BACKUP_RCLONE_REMOTE=... sh /opt/my-profile/scripts/backup-external.sh`
4. Test a restore from the external copy on a disposable stack regularly.

## Prerender and checks
- `PRERENDER_API_URL=http://localhost:8000/api/v1 npm run prerender` also
  prerenders published detail pages (title/description/OG/JSON-LD/noscript).
- `npm run test:a11y` (static accessibility checks) and
  `E2E_BASE_URL=http://localhost:8080 npm run test:e2e` (route/API smoke).
