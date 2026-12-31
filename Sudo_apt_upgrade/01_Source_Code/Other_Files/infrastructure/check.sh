#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
export DEMO_STATUS_REGISTER='{}' LOCAL_EMBEDDING_MODEL="" SIMULATION_GATEWAY=false DISPATCH_BY_CHANNEL=false
export DISPATCH_URL=http://127.0.0.1:8000/mock-api/work-orders INFORMATION_CATEGORIES='[]'
export TEST_PASSWORD="${TEST_PASSWORD:-local-fixture}"
docker compose -f docker-compose.dev.yml --profile test up -d --build --wait
export DATABASE_URL="postgresql://civic_test:${TEST_PASSWORD}@127.0.0.1:55439/civic_test" MIGRATION_DATABASE_URL=""
export GEMINI_API_KEY="" SPEECH_API_KEY="" LANGFUSE_ENABLED=false AUTO_LINK=false AUTO_ROUTE=false AUTO_RESOLUTION=false MOCK_TOKEN="" FALLBACK_ENABLED=false
export REDIS_URL=redis://127.0.0.1:6379/14 CIVIC_TEST=1 LIVE_BROKER=1 LIVE_AI=0 SMTP_HOST="" STORAGE_SERVICE_CREDENTIAL="" AI_ENABLED=false
(cd frontend && npm ci && npm run lint && npm run build)
cd backend
uv sync --frozen
source .venv/bin/activate
ruff check app tests ../tests
ruff format --check app tests ../tests
alembic upgrade head
pytest -q
ALLOWED_ORIGINS='["http://127.0.0.1:15173"]' PYTHONPATH=.:tests pytest -q ../tests/e2e
