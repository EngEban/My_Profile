# Operations

## Deployment checklist
- Set a unique `SECRET_KEY` (>=32 chars), `ENVIRONMENT=production`, `COOKIE_SECURE=true`,
  an https `PUBLIC_SITE_URL`, and explicit `CORS_ORIGINS`. The API refuses to start otherwise.
- TLS/HSTS: terminate TLS at your reverse proxy and send
  `Strict-Transport-Security: max-age=31536000; includeSubDomains` there (the API also sends it
  in staging/production). Nginx sends a CSP for the SPA.
- Trusted proxy: Compose uses the fixed `172.31.254.0/24` network and assigns
  frontend/nginx `172.31.254.10`, backend `172.31.254.20`, and db
  `172.31.254.30`. `TRUSTED_PROXY_IPS` defaults to the exact frontend address
  `172.31.254.10`, and nginx overwrites `X-Forwarded-For` with `$remote_addr`,
  so a client-supplied forwarded address is ignored and each real client IP
  gets its own rate-limit bucket. The pinned uvicorn 0.58.0 does support CIDR
  values in `--forwarded-allow-ips`, but the exact container address is
  narrower than trusting the whole Compose subnet. If `172.31.254.0/24`
  conflicts with your host/VPN network, change the subnet, all three static
  addresses, and `TRUSTED_PROXY_IPS` together.
- TLS terminator in front of nginx: nginx then sees the terminator, not the
  visitor, as `$remote_addr`. Configure nginx `real_ip` for that terminator
  only, for example:
  `set_real_ip_from <terminator-ip-or-cidr>; real_ip_header X-Forwarded-For; real_ip_recursive on;`
  Never use `set_real_ip_from 0.0.0.0/0`. The terminator must overwrite or
  append `X-Forwarded-For` itself and send the original scheme; verify a
  spoofed client header does not become the rate-limit identity.
- Compose passes every variable documented in `.env.example` to the backend
  (the database password goes to `db`, and Compose constructs
  `DATABASE_URL` from it). Optional SMTP/agent/admin values may stay empty.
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
- The frontend image build receives `PUBLIC_SITE_URL` and prerenders the
  static Arabic/English route shells with canonical/hreflang URLs.
- Published detail pages need the running API, which is not reachable during
  the image build. After `docker compose up --build -d` is healthy, run
  `sh scripts/prerender-postdeploy.sh` from the repository root (Node 22 on
  the host). It rebuilds `frontend/dist`, prerenders detail pages from
  `PRERENDER_API_URL` (default `http://localhost:8080/api/v1`), copies the
  result into the running frontend container, tests the nginx config, and
  reloads nginx. Re-run it after publishing content that needs a shell;
  recreate the frontend container to purge shells for deleted content.
- Manual deployment checks: `docker compose config` shows the backend
  environment and fixed addresses; `curl -I http://localhost:8080/` shows
  `Permissions-Policy: camera=(), microphone=(self), geolocation=()`;
  `curl -I http://localhost:8080/feed.xml` returns an XML/RSS content type;
  two different client IPs get separate rate-limit buckets and a spoofed
  `X-Forwarded-For` from a client is ignored.
- `npm run test:a11y` (static accessibility checks) and
  `E2E_BASE_URL=http://localhost:8080 npm run test:e2e` (route/API smoke).
