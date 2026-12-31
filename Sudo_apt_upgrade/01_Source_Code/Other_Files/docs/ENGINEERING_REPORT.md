> The [post-implementation audit](POST_IMPLEMENTATION_AUDIT.md) and [current matrix](PS_COMPLIANCE_MATRIX.md) supersede earlier results below.

# CivicAI engineering report · 26 December 2026

## Scope and readiness

The existing portal now supports six collaborating specialists. The upgrade preserves the legacy flow when the master has not been imported. It adds a private draft before registration, official policies, cited historical outcomes, a conservative incident matcher, preventive SLA handling and authenticated mock HTTP execution. Work was performed in the local repository and a disposable database. No user database, external account, real contact or public deployment was used for verification.

| Target | Assessment |
|---|---|
| Local development | Verified under synthetic test conditions. Normal login needs configured Supabase Auth. |
| Hackathon demo | Local replay and video available. Live model quality, reliable live speech and a publicly inspectable trace remain open. |
| Problem statement | Partial. See [requirement matrix](PS_COMPLIANCE_MATRIX.md). |
| Hosted environment | Unverified. Validate grants, extension support, storage, secrets, TLS, network topology and worker lifecycle. |
| Production | Not ready. Needs institutional approval, privacy review, retention and deletion controls, calibrated thresholds, larger failure tests and a trusted registry. |

## Architecture and code changes

See [two Mermaid diagrams, agent contracts, policy and prediction](MULTI_AGENT_ARCHITECTURE.md). FastAPI and Pydantic enforce authenticated API contracts. PostgreSQL locks and version checks keep domain writes transactional. PostGIS handles radius checks and pgvector supports semantic retrieval. LangGraph and PostgresSaver preserve review state. Celery and Redis move slow work off the registration request. React, Vite, TypeScript and TanStack Query expose the role-specific views. React Hook Form and Zod validate intake. Leaflet supports pin confirmation, Recharts displays operations and i18next supplies translations.

| Paths | Change |
|---|---|
| `datasets/official`, `backend/app/catalog.py`, migrations 002 and 003 | Official files, importer, evidence lineage, drafts, audit actor, verified answers, dispatch and simulation records. |
| `backend/app/ai` | Intake, typed specialists, resumed graph, scheduled graph and optional trace adapter. |
| `backend/app/modules`, `workers/jobs.py` | Authorization, protected projections, assignment, duplicate checks, alerts, notifications, loopback delivery and retries. |
| `frontend/src/pages` and `services/api.ts` | Citizen preview, official category names, review evidence, audit actor, capacity and mock delivery receipts. |
| `.env.example`, `infrastructure`, `backend/pyproject.toml`, `uv.lock` | Safe defaults, test isolation, grants and locked packages. |
| `contracts/openapi.json`, `backend/tests/test_agents.py`, `tests/e2e` | API snapshot, integration scenarios, browser coverage and walkthrough renderer. |

## Verification evidence

The original baseline recorded 34 backend passes, one live skip and one browser pass. The final checks used PostgreSQL with PostGIS and pgvector and Redis database 14 under Docker Compose project civicqa. Tests were run with AI and external endpoints disabled except for explicit test fixtures. The isolated suite uses a disposable database and must never target a shared database.

| Commands executed | Observed result |
|---|---|
| `docker compose -p civicqa --profile test -f docker-compose.dev.yml up -d --wait test-db redis` | Local services ready. |
| `alembic upgrade head` and `python -m app.catalog import` twice | Migrations applied incrementally. Import yielded 20 departments, 30 categories and 800 history rows. Repeat skipped. |
| `pytest -q --tb=short --durations=5` | 47 passed, 0 failed, 1 skipped in 12.43 s. The opt-in live test was skipped. |
| `PYTHONPATH=.:tests pytest ../tests/e2e -q --tb=short` with test origin and demo frames | 1 passed in 11.25 s. Actual browser and API, intercepted Auth, synthetic accounts. |
| `ruff check app tests migrations ../tests` and `ruff format --check app tests ../tests migrations` | Passed. OpenAPI regenerated via `python -m app.contracts` and checked by test_contract. |
| `npm run lint` and `npm run build` | Passed including TypeScript. Vite completed in 7.54 s with a Zod annotation warning. |
| `python ../tests/e2e/demo.py` and imageio-ffmpeg frame count | 126 frames at 1 fps, 126 seconds. |

Earlier failures exposed a lost forecast, missing eligibility for a verified non-geographic information lookup and a browser selector problem. These were fixed and the relevant suites rerun. Security checks cover owner isolation, JWT, restricted staff, suppression of protected embedding calls, fabricated instructions, conflicting assets, stale policy and trace field exclusion. Redis delivery uses an in-process worker. Most graph jobs invoke the task directly. The HTTP test starts a real loopback receiver.

## Performance and AI evaluation

An in-process warm benchmark used Python perf_counter around 20 full CSV reads and 100 local intake runs for “Irregular water supply in Nanded”. Median and nearest-rank p95 were 9.70/15.45 ms for parsing and 4.38/5.68 ms for intake. This excludes network, cold initialization, browser, PostgreSQL and queue latency. Older k6 measurements predate this upgrade.

The C004 assignment test counted zero text-model calls and one fixture embedding. The C030 test fails on any embedding request and passed. Ambiguous opt-in input attempted one mocked classification that raised provider unavailability. Protected retry caused no second call. These are fixture invocation counts. No live provider token, cost, transcription, accuracy or throughput measurements were obtained. Local matching avoids redundant classification. One query vector is reused across retrieval and duplicate scoring. Policy, forecasting, actions and notification templates are deterministic. The importer skips indexed rows for the same model space.

## Runbook and unresolved gates

Follow the [setup and demo guide](DEMO_GUIDE.md) for exact dependency, import, embedding, service, role and test commands. [Observability](OBSERVABILITY.md) explains the blocked public demonstration. Keys may exist locally. No hosted Gemini, fallback, speech, Supabase, SMTP or Langfuse service was verified. Full historical vector generation remains pending. No real messages or public traces were sent.

The system assumes API and worker share loopback for the mock receiver. Separate containers require an explicitly trusted internal destination. The verified-answer table requires an independently privileged writer and the runtime grants in infrastructure/grants.sql. The 002 migration is intentionally forward-only. Validate backup restoration, automatic routing thresholds, restrictive database grants, protected case usability, reviewer handoffs and language coverage before any pilot.
