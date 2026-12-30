# MY_PROFILE — Personal Portfolio & Full-Stack CMS

A full-stack portfolio and content management system built with **React 18 + TypeScript + Vite 7** and **FastAPI + SQLAlchemy + Alembic**, using SQLite for local development and PostgreSQL via Docker Compose for deployment.

The CMS lets the owner manage projects, research, articles, skills, experience, education, media, messages, website settings, and custom public pages without editing React source files for each content update.


## Features

- Public portfolio: Home, About, Projects, Research, Blog, Skills, Contact, and detail pages.
- Bilingual English/Arabic content with language-specific `/en/...` and `/ar/...` routes, RTL/LTR document direction (English default), the dark copper visual identity with self-hosted fonts, and responsive layouts.
- Protected admin CMS with real database statistics, profile completion checks, CRUD for content, media reuse, contact inbox, settings, password change, and optional TOTP MFA for the admin account.
- Profile agent: a bilingual visitor chat that answers from published CMS content and owner-approved persona knowledge, records and classifies client requests as leads for the owner's decision, and never promises a price, deadline, or acceptance. Deterministic answers work without any provider key.
- Agent control dashboard (`/admin/agent`): knowledge/persona (EN/AR), rules and limits, multiple LLM providers (Groq, Gemini, OpenRouter, Cerebras, Mistral, custom OpenAI-compatible) in a priority fallback chain with daily caps and usage, and SMTP notification settings with a test email. Provider keys and the SMTP password are stored encrypted (Fernet, key from `AGENT_SECRETS_KEY`) and never shown after saving. The legacy env provider/SMTP settings remain as fallback when no dashboard provider/settings are configured.
- Dynamic custom Page Builder: create bilingual pages from safe content blocks, preview before publishing, set SEO metadata, and optionally add them to public navigation.
- Case-study fields for projects: problem, solution, contribution, architecture, engineering decisions, challenges, and results.
- FastAPI REST API, HttpOnly admin cookie, Argon2 password hashing, server-side authorization, database-backed rate limiting, upload validation, request IDs, and activity log.
- Alembic migrations; application startup does not mutate the database schema.
- Dynamic sitemap with published content and language alternates, robots.txt, an RSS feed of published articles (`/feed.xml`), JSON-LD metadata, and Open Graph metadata.
- Prerendered static shells for the 7 public routes in both languages (14 shells with correct lang/title/description/canonical/hreflang), plus a post-deploy script that prerenders published detail pages from the running API.
- Docker Compose deployment with PostgreSQL, Nginx, health checks for all services, bounded container logging, and persistent volumes. The backend container entrypoint applies Alembic migrations before starting Uvicorn; the API process itself never mutates the schema at startup.

## Requirements

- Python 3.11+ (Docker image uses Python 3.12)
- Node.js 22 LTS (the version used by CI and the frontend Docker image; Vite 7 requires Node 20.19+ or 22.12+) and npm
- Docker Desktop for the Compose deployment

## Local development (Windows PowerShell)

### Backend

```powershell
cd backend
python -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item ..\.env.example .env
```

Edit `backend/.env` for local development:

```env
ENVIRONMENT=development
DATABASE_URL=sqlite:///./portfolio.db
SECRET_KEY=generate-a-unique-random-secret-of-at-least-32-characters
ACCESS_TOKEN_EXPIRE_MINUTES=480
COOKIE_SECURE=false
COOKIE_SAMESITE=lax
CORS_ORIGINS=http://localhost:5173,http://127.0.0.1:5173
PUBLIC_SITE_URL=http://localhost:5173
UPLOAD_DIR=./uploads
MAX_UPLOAD_SIZE_MB=12
```

Generate a secret:

```powershell
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

Apply database migrations before starting the server or creating an administrator:

```powershell
python -m alembic upgrade head
python -m app.scripts.create_admin --email admin@example.com
uvicorn app.main:app --reload --port 8000
```

### Frontend

In a second terminal:

```powershell
cd frontend
npm ci
npm run dev
```

The project includes `package.json` and `package-lock.json`; install reproducibly with `npm ci`. Backend production dependencies are locked in `backend/requirements.lock.txt` (dev tools in `requirements-dev.txt`). See `docs/OPERATIONS.md` for deployment, backup and restore.

## Local URLs

| Service | URL |
|---|---|
| Public site | http://localhost:5173 |
| Admin login | http://localhost:5173/admin/login |
| FastAPI docs | http://localhost:8000/docs |
| Health check | http://localhost:8000/health |
| Sitemap | http://localhost:8000/sitemap.xml |
| Robots | http://localhost:8000/robots.txt |

## Admin workflow

1. Configure the profile, biography, contact details, social links, portrait, and CV.
2. Upload assets to Media Library and set descriptive Alt Text.
3. Create a project and complete its case-study content. Save as Draft until ready, then Publish.
4. Create research records, articles, skills, experience, education, and certifications.
5. Use **Pages** to create custom bilingual public pages from Heading, Markdown, Image, Callout, Features, and Button blocks. Reorder blocks, preview, set SEO and navigation visibility, then publish.
6. Published custom pages can appear automatically in the public header and footer navigation. Draft and archived pages are not publicly served.
7. Manage contact messages in the admin inbox. Replies currently open the visitor's email address in the local mail application; server-side SMTP sending requires provider configuration.

The Page Builder supports content pages; it is not a free-form visual editor for arbitrary React layouts or executable HTML/JavaScript.

## Database migrations

The default local SQLite database is `backend/portfolio.db`. Docker Compose uses PostgreSQL in a named volume.

```powershell
cd backend
python -m alembic current
python -m alembic upgrade head
```

Do not delete an existing database to apply an update. Back it up first and add new schema changes through Alembic migrations. The API process does not call `Base.metadata.create_all()` at startup.

## Backups

Local SQLite and uploads:

```powershell
.\scripts\backup.ps1 -Mode sqlite
```

Docker PostgreSQL and uploads:

```powershell
.\scripts\backup.ps1 -Mode docker
```

Backups are stored in `backups/`. Keep copies off-device and test restoration periodically.

## Docker Compose

1. Copy `.env.example` to `.env` in the repository root.
2. Set unique `POSTGRES_PASSWORD` and `SECRET_KEY` values. A hex database password avoids URI-encoding issues; generate values with `python -c "import secrets; print(secrets.token_hex(32))"` and `python -c "import secrets; print(secrets.token_urlsafe(48))"`. Never commit `.env`.
3. Set `PUBLIC_SITE_URL` and `CORS_ORIGINS` to the real public origin.
4. Production must use HTTPS and `COOKIE_SECURE=true`, with a trusted TLS reverse proxy in front of Nginx. Backend and PostgreSQL should not be exposed directly to the Internet.
5. For local HTTP-only Compose testing, set `ENVIRONMENT=development`, `COOKIE_SECURE=false`, `PUBLIC_SITE_URL=http://localhost:8080`, and `CORS_ORIGINS=http://localhost:8080`.
6. Start services:

```powershell
docker compose up --build -d
```

The backend entrypoint runs `alembic upgrade head` before starting Uvicorn. Wait for the backend health check to pass, then create the administrator:

```powershell
docker compose exec backend python -m app.scripts.create_admin --email admin@example.com
```

Open `http://localhost:8080/admin/login` for local Compose testing.

After the stack is healthy, prerender published detail pages with
`sh scripts/prerender-postdeploy.sh` (see `docs/OPERATIONS.md`).

## Testing

CI (`.github/workflows/ci.yml`) runs six jobs on push/pull request:
backend (ruff + mypy, pytest with coverage, API-contract check, offline
agent evaluation, migration upgrade/downgrade/upgrade, pip-audit),
postgres-migrations (migrations and the full suite on PostgreSQL),
frontend (typecheck, build, prerender, accessibility check, npm audit),
e2e (seeded smoke test against the running backend and frontend preview),
docker (both images build), and compose (the full stack starts healthy
and passes header/feed/agent checks).

Locally:

```powershell
cd backend
python -m pytest -q
python ..\scripts\agent_eval.py
```

```powershell
cd frontend
npm run typecheck
npm run build
npm run prerender
npm run test:a11y
```

Also perform browser QA on mobile and desktop in both languages, covering authentication, media upload, publishing, navigation, contact form, network failures, and keyboard accessibility.

## SEO and rendering notes

- Public pages update title, description, canonical, hreflang, Open Graph, and applicable JSON-LD metadata.
- FastAPI generates a sitemap for the public routes and published content only. `robots.txt` allows `/api/v1/public/` for crawlers while discouraging admin, auth, and other API routes.
- The frontend is a React SPA with prerendered static shells: the build prerenders the 7 public routes in English and Arabic (14 shells), and `scripts/prerender-postdeploy.sh` prerenders published detail pages after deployment. There is no SSR; content itself hydrates in the browser.
- Lazy image loading is used in main content views, but automatic server-side WebP/AVIF conversion and full image compression are not enabled by default.
- No claim is made that Lighthouse or Core Web Vitals have been measured on real devices.

## External integrations / not enabled by default

- SMTP provider for sending email from the server (notification outbox is built in; it stays disabled until SMTP settings are provided).
- Optional LLM provider for the profile agent (off by default; deterministic answers need no key).
- Email-based password reset (authenticated password change is available).
- Scheduled article publication.
- S3-compatible object storage (local filesystem/Docker volume is used).
- Redis-based rate limiting (current rate-limit events are persisted in the database).
- Advanced analytics.

## Security checklist

- Keep `.env`, database files, uploaded media, and secrets out of Git.
- Use unique strong production secrets.
- Use HTTPS and `COOKIE_SECURE=true` in production.
- Restrict CORS to trusted origins.
- Do not expose PostgreSQL or the backend directly to the public Internet.
- Back up the database and uploads and test restoration.
- Validate file uploads and monitor storage usage.

## Project structure

```text
My_Profile/
├── backend/            # FastAPI app, SQLAlchemy models, Alembic migrations, tests
│   └── agent_knowledge/  # Owner-approved persona + agent eval cases
├── frontend/           # React pages, layouts, CMS, styles, prerender scripts
├── scripts/            # Backup/restore, prerender-postdeploy, agent eval, API contract
├── docs/               # Operations, API contract, profile-agent and setup guides
├── .github/workflows/  # CI (six jobs)
├── docker-compose.yml
├── .env.example
├── README.md
└── README_AR.md
```
