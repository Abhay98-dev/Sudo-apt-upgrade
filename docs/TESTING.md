# Local verification · 24 December 2026

Local Ubuntu x86-64, Python 3.14.4, uv 0.14.0, Node 22.22.1, PostgreSQL 18.7, pgvector 0.8.1, PostGIS 3.6, Redis 8 on private temporary Unix sockets. Chrome ran headless. No hosted services participated.

| Gate | Actual outcome |
| --- | --- |
| Alembic upgrade, downgrade, upgrade | Passed on an empty disposable database. Repeated demonstration seeding produced eight rules. |
| Backend pytest with LIVE_BROKER=1 | 34 passed, 1 skipped. The opt-in LIVE_AI test requires authorized API credentials. |
| Browser pytest and Playwright | 1 passed. Marathi map intake, manual assignment, resolution, citizen timeline and notifications. Hindi mobile intake, human review and graph resume. |
| Static checks | Ruff lint and format, ESLint, TypeScript and Vite production build passed. Vite reported annotation warnings in Zod. |
| Contract | Generated OpenAPI snapshot matched the API. |
| Smoke | Local Vite and Uvicorn responded. Database and Redis reported ready. PostGIS version query and zero vector distance check succeeded. |
| Additional regressions | Reopening, feedback, revocation of reviewer access, both text providers returning malformed payloads and opt-in email through an in-memory SMTP fixture passed. |
| Provider and storage adapters | Deterministic fixtures only. The JWT tests sign ephemeral local tokens. The browser intercepts the Auth endpoint and uses the actual API and database. No Supabase hosting asserted. |
| Real background delivery | In-process Celery test worker consumed a notification from Redis. AI execution and most failure tests invoke the task directly. Simulated expired claim and republish, rollback, 429, timeout, malformed output, provider failure, broker error, access denial, duplicate delivery and escalation replay. |

## Loopback k6 1.2.3

One API process, one signed synthetic account, two iterations per virtual user (one unique submission then one queue read), no external AI or media. The initial 100-user burst produced 122 failures from pool timeouts. Membership lookups now release their connection before endpoint dispatch and the API caps concurrent handling. The first retest recorded p95 of 498.22 ms at 100 users. The following later run includes the final response schemas and ORM membership lookup.

| Virtual users | Requests | Failed | Mean | Combined p95 |
| ---: | ---: | ---: | ---: | ---: |
| 10 | 20 | 0 | 49.90 ms | 86.45 ms |
| 50 | 100 | 0 | 188.53 ms | 289.97 ms |
| 100 | 200 | 0 | 370.69 ms | 544.46 ms |

These are short bursts. No separate per-route percentile, sustained throughput, production concurrency, AI latency or free-tier capacity has been established. The 100-user p95 warrants further measurement.

## Reproduce

With Docker installed, use infrastructure/check.sh from the project root. This path is prepared but was not run locally because Docker was absent. For direct tests use backend as the working directory with a disposable local PostgreSQL database named civic_test and dedicated Redis. Export DATABASE_URL and REDIS_URL first. Disable any external integrations. Tests truncate application data in that test database.

```bash
uv sync --frozen
source .venv/bin/activate
alembic upgrade head
export CIVIC_TEST=1 LIVE_BROKER=1
ruff check app tests ../tests
ruff format --check app tests ../tests
pytest -q
ALLOWED_ORIGINS='["http://127.0.0.1:15173"]' PYTHONPATH=.:tests pytest -q ../tests/e2e
PYTHONPATH=.:tests python ../tests/load/run.py
```

Install frontend dependencies with npm ci before the browser step. Use npm run lint and npm run build in frontend. The load harness requires k6 on PATH. It binds only loopback. MODE=read or MODE=write selects a single operation. Running repeated bursts within a minute can trigger rate limits.

With authorized synthetic-provider configuration only, run `LIVE_AI=1 uv run pytest tests/test_live.py`. Index history and run `uv run python -m app.ai.evaluate` for a preliminary language matrix, macro F1, department agreement and category hit rate. Actual relevance labels, duplicate precision and recall, speech error rates and human calibration remain unverified.
