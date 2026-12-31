#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
test -s .env && test -s frontend/.env || { echo "Configure .env and frontend/.env (see docs/DEVELOPMENT_SETUP.md)"; exit 1; }
docker compose -f docker-compose.dev.yml up -d --wait redis
(cd frontend && npm ci)
(cd backend && uv sync --frozen && uv run alembic upgrade head && uv run python -m app.seed && uv run python -m app.ai.graph)
pids=()
cleanup() {
  for pid in "${pids[@]}"; do kill "$pid" 2>/dev/null || true; done
}
trap cleanup EXIT
(cd frontend && exec node_modules/.bin/vite --strictPort) &
pids+=("$!")
cd backend
source .venv/bin/activate
# Keep the shared loopback credential in backend process memory only.
MOCK_TOKEN="$(python -c 'import secrets; from app.core.config import settings; print(settings.mock_token or secrets.token_urlsafe(32))')"
export MOCK_TOKEN
[[ ${#MOCK_TOKEN} -ge 24 ]] || { echo "MOCK_TOKEN must have at least 24 characters"; exit 1; }
if python -c 'from app.core.config import settings; raise SystemExit(not settings.simulation_gateway)'; then
  uvicorn app.demo_gateway:app --host 127.0.0.1 --port 8011 --no-access-log &
  pids+=("$!")
fi
uvicorn app.main:app --no-access-log &
pids+=("$!")
celery -A app.workers.jobs:app worker -Q ai,maintenance,notifications --concurrency=2 --loglevel=WARNING &
pids+=("$!")
celery -A app.workers.jobs:app beat --loglevel=WARNING &
pids+=("$!")
python -m app.workers.jobs &
pids+=("$!")
wait -n
