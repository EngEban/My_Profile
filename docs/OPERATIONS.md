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
