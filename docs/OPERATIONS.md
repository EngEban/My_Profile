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
- `X-Forwarded-Proto`: nginx writes `$scheme` by default and never forwards
  a client-supplied value, so direct exposure cannot spoof the scheme.
  Only behind the trusted terminator above (which overwrites the header)
  may you switch the two `proxy_set_header X-Forwarded-Proto` lines in
  `frontend/deploy-nginx.conf` to `$http_x_forwarded_proto`, together with
  the `real_ip` configuration for that terminator.
- CSP `img-src` deliberately keeps `https:`: CMS markdown and custom-page
  blocks may embed owner-chosen external images, and restricting images
  to `'self'` would break that owner content. The accepted tradeoff is
  that a compromised owner account could reference third-party images
  (tracking pixels); `script-src 'self'` remains the XSS barrier. Tighten
  `img-src` in `frontend/nginx-security-headers.conf` only if external
  embedded images are not used.
- Upload size alignment: nginx `client_max_body_size` (14m) must stay
  above `MAX_UPLOAD_SIZE_MB` (default 12) plus multipart overhead. Raise
  both together; the backend limit alone does not raise the proxy limit.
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
  It fails with a nonzero exit if the database/uploads source is missing or an
  artifact ends up empty, and retention only deletes `portfolio-*`/`uploads-*`
  files (plus sidecars) inside `BACKUP_ROOT`, never unrelated files there.
- Encrypted artifacts also get a `.hmac` sidecar (HMAC-SHA256 with a
  PBKDF2-derived key), because openssl AES-256-CBC has no built-in MAC.
  `restore.sh` verifies it when present; older `.enc` backups without one
  still restore, with a warning. Keep `.sha256`/`.hmac` sidecars and the
  original filenames with each artifact.
- `sh scripts/restore.sh <db> <uploads> docker` requires both `.sha256`
  sidecars (missing checksum = refused), inspects the uploads archive for
  unsafe paths/links before extracting, stages decrypted plaintext in a
  private temp directory that is deleted afterwards, and asks you to type
  `restore` to confirm. Automation must pass `--yes` (or `RESTORE_YES=1`)
  explicitly. Docker mode stops the backend container first and restarts it
  only after a successful restore; in sqlite mode stop the local backend
  yourself first. `RESTORE_TARGET_DIR` restores sqlite backups into a
  staging directory instead of `backend/`.
- `scripts/backup.ps1` mirrors the fail-loud/checksum/scoped-retention
  behavior on Windows, but has no passphrase encryption and its sqlite
  uploads artifact is a `.zip`; use `backup.sh` for encrypted backups that
  `restore.sh` consumes directly.
- Schedule it (cron/systemd timer), copy backups off-device, and test a
  restore on a disposable stack regularly.
- Backups contain password hashes and contact-message PII: encrypt and restrict access.
- Contact messages and activity logs are pruned at startup after
  `CONTACT_RETENTION_DAYS` / `ACTIVITY_RETENTION_DAYS` (default 365).

## Dependencies
- Frontend: `npm ci` from `package-lock.json`. Backend production image installs
  `requirements.lock.txt` (exact pins, including transitive dependencies);
  `requirements.txt` declares the allowed ranges and must stay compatible
  with every lock pin. `requirements-dev.txt` declares the dev tools;
  `requirements-dev.lock.txt` pins them and their transitive dependencies.
- CI installs exactly `requirements.lock.txt` + `requirements-dev.lock.txt`
  (the same files it audits) and runs `pip-audit` against both, plus
  `npm audit` for the
  frontend. A red audit means a known-vulnerable pin: update it deliberately.
- Dependabot (`.github/dependabot.yml`) proposes weekly grouped updates for
  pip, npm, GitHub Actions and Docker/Compose images. Review Python PRs so
  `requirements.txt`, `requirements-dev.txt` and `requirements.lock.txt`
  move together; never merge a lock bump that breaks the declared ranges.
- Update locks deliberately, run CI, and review audit output.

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

## Retention
- A daily purge (claimed atomically across workers; a failed purge does
  not consume the day's claim and retries on the next poll) deletes:
  contact messages after `CONTACT_RETENTION_DAYS`, soft-deleted messages
  after `DELETED_MESSAGE_RETENTION_DAYS`, activity logs after
  `ACTIVITY_RETENTION_DAYS`, rate-limit hits after
  `RATE_LIMIT_RETENTION_DAYS` (7), sent/failed notification outbox rows
  after `OUTBOX_RETENTION_DAYS` (30), content revisions older than
  `CONTENT_REVISION_RETENTION_DAYS` (365, newest per entity always kept)
  capped at `CONTENT_REVISION_MAX_PER_ENTITY` (50), and LLM usage rows
  after `AGENT_LLM_USAGE_RETENTION_DAYS` (90).
- Agent sessions purge by last activity (newest message or session
  update) after `AGENT_RETENTION_DAYS`, not by creation date.
- Accepted agent leads survive the session purge as owner business
  records. **Owner decision needed:** they are kept indefinitely by
  default (`ACCEPTED_LEAD_RETENTION_DAYS=0`); set a positive value only
  if old accepted leads (client contact details) should be purged
  automatically after that many days without updates.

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

## Agent control authority and email delivery semantics

- Dashboard settings are authoritative once the owner saves them:
  disabling SMTP notifications or all LLM providers in the dashboard
  really disables them; env values are only a pre-dashboard fallback
  (seeded into the DB on first use, SMTP password included, encrypted).
- Outbound provider/SMTP hosts must resolve to public addresses
  (SSRF guard, re-checked at connect time). Internal relays/models
  need the explicit operator opt-ins `SMTP_ALLOW_INTERNAL_HOST` /
  `AGENT_ALLOW_INTERNAL_PROVIDER_HOSTS`.
- SMTP AUTH is never sent without TLS; port 465 uses implicit TLS,
  other ports use STARTTLS.
- Email delivery is **at-least-once**: if the process dies after the
  SMTP server accepts a message but before the outbox row is marked
  sent, the row is retried and the owner may receive a duplicate.
  Every outbox email carries a stable `Message-ID`
  (`<outbox-{id}@portfolio>`) so receivers can dedupe. Pending rows
  expire and are scrubbed of visitor text after
  `NOTIFICATION_OUTBOX_PENDING_MAX_DAYS` (default 7).
