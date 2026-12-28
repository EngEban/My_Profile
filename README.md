# MY_PROFILE — Personal Portfolio & Full-Stack CMS

A full-stack portfolio and content management system built with **React 18 + TypeScript + Vite** and **FastAPI + SQLAlchemy + Alembic**, using SQLite for local development and PostgreSQL via Docker Compose for deployment.

The CMS lets the owner manage projects, research, articles, skills, experience, education, media, messages, website settings, and custom public pages without editing React source files for each content update.

> This archive intentionally excludes `node_modules`, Python virtual environments, local databases, uploaded files, and secrets. No npm installation was performed while preparing this archive.

## Features

- Public portfolio: Home, About, Projects, Research, Blog, Skills, Contact, and detail pages.
- Bilingual English/Arabic content with language-specific `/en/...` and `/ar/...` routes, RTL/LTR document direction (English default), the dark copper visual identity with self-hosted fonts, and responsive layouts.
- Protected admin CMS with real database statistics, profile completion checks, CRUD for content, media reuse, contact inbox, settings, and password change.
- Dynamic custom Page Builder: create bilingual pages from safe content blocks, preview before publishing, set SEO metadata, and optionally add them to public navigation.
- Case-study fields for projects: problem, solution, contribution, architecture, engineering decisions, challenges, and results.
- FastAPI REST API, HttpOnly admin cookie, Argon2 password hashing, server-side authorization, database-backed rate limiting, upload validation, request IDs, and activity log.
- Alembic migrations; application startup does not mutate the database schema.
- Dynamic sitemap with published content and language alternates, robots.txt, JSON-LD metadata, and Open Graph metadata.
- Docker Compose deployment with PostgreSQL, Nginx, health checks, migration-on-startup, and persistent volumes.

## Requirements

- Python 3.11+ (Docker image uses Python 3.12)
- Node.js LTS compatible with Vite 5 and npm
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

Backend:

```powershell
cd backend
python -m pytest -q
```

Frontend production build:

```powershell
cd frontend
npm run build
```

Also perform browser QA on mobile and desktop in both languages, covering authentication, media upload, publishing, navigation, contact form, network failures, and keyboard accessibility.

## SEO and rendering notes

- Public pages update title, description, canonical, hreflang, Open Graph, and applicable JSON-LD metadata.
- FastAPI generates a sitemap for the public routes and published content only. `robots.txt` allows `/api/v1/public/` for crawlers while discouraging admin, auth, and other API routes.
- The current frontend is a React SPA. It does not implement SSR or route-by-route static HTML prerendering; client-side metadata is not a full replacement for server rendering. SSR/Prerendering should be a separately tested deployment milestone if search discoverability is critical.
- Lazy image loading is used in main content views, but automatic server-side WebP/AVIF conversion and full image compression are not enabled by default.
- No claim is made that Lighthouse or Core Web Vitals have been measured on real devices as part of this archive.

## External integrations / not enabled by default

- SMTP provider for sending email from the server.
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
├── backend/       # FastAPI, SQLAlchemy models, Alembic migrations, tests
├── frontend/      # React pages, layouts, CMS, styles
├── scripts/       # Backup utility
├── docker-compose.yml
├── .env.example
├── README.md
└── README_AR.md
```
