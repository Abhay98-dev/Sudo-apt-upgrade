> The [post-implementation audit](POST_IMPLEMENTATION_AUDIT.md) and [current matrix](PS_COMPLIANCE_MATRIX.md) supersede earlier results below.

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

## Independent rerun · 26 December 2026

Baseline on the inherited six-agent workspace was 47 passed and one skipped in 11.77 s, plus one browser pass in 10.88 s. After audit fixes, 63 backend tests passed, zero failed and the live provider test was skipped in 20.45 s. Chrome passed the extended four-role scenario in 12.20 s. Ruff reported clean checks and 55 formatted Python files. ESLint and TypeScript passed. Vite built in 6.21 s with a nonfatal Zod annotation warning. The OpenAPI snapshot was regenerated and test_contract passed.

Reproduction from the repository root requires free local ports, Docker Compose, uv, Node and Chrome. The test fixture truncates the disposable civic_test database. Do not point it at an application database. The project name below keeps the container names separate. Stop the development server first.

```bash
docker compose -p civicqa --profile test -f docker-compose.dev.yml up -d --wait test-db redis
(cd frontend && npm ci && npm run lint && npm run build)
cd backend
uv sync --frozen
source .venv/bin/activate
export DATABASE_URL=postgresql://civic_test:local-fixture@127.0.0.1:55439/civic_test
export MIGRATION_DATABASE_URL='' REDIS_URL=redis://127.0.0.1:6379/14
export CIVIC_TEST=1 LIVE_BROKER=1 LIVE_AI=0 AI_ENABLED=false AUTO_ROUTE=false AUTO_RESOLUTION=false AUTO_LINK=false
export GEMINI_API_KEY='' FALLBACK_ENABLED=false SPEECH_API_KEY='' LANGFUSE_ENABLED=false SMTP_HOST='' MOCK_TOKEN=''
export PYTHONPATH=.:tests ALLOWED_ORIGINS='["http://127.0.0.1:15173"]'
export DEMO_FRAMES="$(mktemp -d)"
ruff check app migrations tests ../tests
ruff format --check app migrations tests ../tests
alembic upgrade head
pytest -q --tb=short --durations=6
pytest -q --tb=short ../tests/e2e
python -m app.ai.evaluate_catalog
DEMO_OUTPUT=../../CivicAI-audited-demo.mp4 python ../tests/e2e/demo.py
# Run the optional isolated load tests in PERFORMANCE.md before stopping services.
docker compose -p civicqa --profile test -f ../docker-compose.dev.yml stop test-db redis
```

The runtime grants test creates a non-login role in a transaction and rolls back. It needs the disposable Compose database owner. Running the suite repeatedly within a minute may reach the real per-IP limit. The measured environment already had installed dependencies. The installation lines are for reproduction. No approval to publish data is implied.

New tests exercise protected edits, label fragmentation, multilingual descriptions, impact priority, vector reuse, simultaneous submissions and workers, late review revocation, HTTP receipt replay, stale trusted answers, time arithmetic, department capacity, scoped grants and actual SDK export to an in-memory sink. The live provider test was intentionally left opt-in. See [performance](PERFORMANCE.md) for measurement scope.

## Targeted continuation

The 63-pass run above is the last full run. The later 10-test selection passed in 5.36 seconds and Chrome passed in 11.66 seconds after the notification and admin changes. The new preflight and simulation checks are included in the 10. Alembic warned about the legacy path separator. After adding the explicit setting and validating the disposable receipt constraint, three focused tests passed in 2.37 seconds without the warning. These selections overlap. The figures must not be summed into a new full-suite result. No hosted model request, new corpus indexing or repeated load test was needed. Final ESLint, TypeScript and Vite build succeeded in the frontend, with Vite reporting 6.12 seconds. Ruff checked 57 formatted Python files.

Use the isolated environment above for these commands.

```bash
alembic current
python -m app.preflight --database
pytest -q --tb=short tests/test_health.py tests/test_agents.py::test_preflight_and_trace_link tests/test_agents.py::test_simulation_templates tests/test_agents.py::test_workorder tests/test_agents.py::test_shared_lifecycle tests/test_cases.py::test_admin_metrics tests/test_broker.py tests/test_graph.py::test_restricted
pytest -q --tb=short ../tests/e2e
pytest -q tests/test_agents.py::test_preflight_and_trace_link tests/test_agents.py::test_receiver_guards tests/test_agents.py::test_simulation_templates
```

## 27 December 2026 · Continuous case memory

The isolated database upgraded through 006. The backend suite with LIVE_BROKER=1 passed 80 tests with only the opt-in live provider check skipped (51.27 seconds). Of these, 14 checks in tests/test_learning.py cover both rating orders, role-confirmed resolution, sensitive and stale exclusions, screening, tenant and model isolation, citation in a later review, withdrawal during and after embedding, catalog change, vector reuse, repeated delivery and provider failure recovery. Embeddings used test fixtures. No new citizen-derived vector was sent to a hosted provider during these checks.

To repeat the focused tests use the isolated test configuration above with LEARN_FROM_CLOSURES=true, migration 006 and the local database and Redis running. From backend run `pytest -q tests/test_learning.py`. Never run the fixture suite on an application database.

The four-role Chrome scenario passed in 18.32 seconds after adding an explicit accessible rating label. It checks the initially disabled feedback action, deliberate rating selection and admin learning counts. ESLint, TypeScript and Vite passed. The final Vite build took 9.03 seconds with the existing dependency annotation warning.

## Local Docker copy checks

`tests/local/check_samples.py` runs the complaints in `datasets/local_checks.json` through the real API and workers and checks the routing, the combined confidence and the safety rules. It needs a local Docker PostgreSQL copy of the project database and local Redis. It works in a separate database named `civic_samples`, which it creates from the copy and deletes at the end, so the copy does not change. It refuses any address other than 127.0.0.1.

From `backend`, with the virtual environment active:

```bash
export LOCAL_COPY_URL=postgresql://USER:PASSWORD@127.0.0.1:PORT/DATABASE
python ../tests/local/check_samples.py
```

The Gemini key and model names are read from `.env`. Set `CIVIC_ENV_FILE` to use another file. Only the synthetic sample text is sent to Gemini, and each run uses some of the key's quota. A copy that holds real complaints must stay private and must not be committed.
