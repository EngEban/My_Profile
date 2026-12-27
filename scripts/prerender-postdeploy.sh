#!/bin/sh
# Prerender published detail pages after the Compose stack is running.
#
# The backend is not reachable during `docker compose build`, so detail-page
# prerendering cannot happen in the frontend image build. This post-deploy
# step builds the frontend on the host (Node 22 required), asks the running
# public API for published content, copies the generated dist/ into the
# running frontend container, and reloads nginx.
#
# Usage:
#   PUBLIC_SITE_URL=https://example.com sh scripts/prerender-postdeploy.sh
# Optional:
#   PRERENDER_API_URL=http://localhost:8080/api/v1  (default)
#   SKIP_NPM_CI=1  reuse an existing frontend/node_modules
set -eu

ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
cd "$ROOT"

if [ -z "${PUBLIC_SITE_URL:-}" ] && [ -f .env ]; then
  # Read only this one non-secret value; never source the whole .env file.
  PUBLIC_SITE_URL=$(sed -n 's/^PUBLIC_SITE_URL=//p' .env | tail -n 1 | tr -d '\r' | sed 's/^"//; s/"$//; s/^'\''//; s/'\''$//')
  export PUBLIC_SITE_URL
fi
: "${PUBLIC_SITE_URL:?Set PUBLIC_SITE_URL to the public site origin}"

PRERENDER_API_URL=${PRERENDER_API_URL:-http://localhost:8080/api/v1}
export PRERENDER_API_URL

docker compose ps --status running frontend >/dev/null
if [ "${SKIP_NPM_CI:-}" != "1" ]; then
  npm --prefix frontend ci
fi
VITE_API_BASE_URL=/api/v1 npm --prefix frontend run build
npm --prefix frontend run prerender

docker compose cp frontend/dist/. frontend:/usr/share/nginx/html/
docker compose exec -T frontend nginx -t
docker compose exec -T frontend nginx -s reload

echo "Detail pages prerendered from $PRERENDER_API_URL and copied to the frontend container."
echo "Rebuild/recreate the frontend container to purge shells for deleted content."
