> The [post-implementation audit](POST_IMPLEMENTATION_AUDIT.md) and [current matrix](PS_COMPLIANCE_MATRIX.md) supersede earlier results below.

# CivicAI local milestone ledger

Work in the local workspace only. No checklist merge gate is claimed. TESTED means the listed local behavior ran successfully. IMPLEMENTED records code present without full acceptance. IN_PROGRESS includes partial and unverified requirements. BLOCKED needs an external decision or credential. NOT_STARTED covers deferred items.

Backend paths starting with app refer to backend/app. Exact dependencies are in backend/uv.lock and frontend/package-lock.json. M1 uses FastAPI, React and Vite. M2 adds SQLAlchemy, Alembic, Supabase JWT and Leaflet. M3 and M4 use PostgreSQL extensions, Redis, Celery, HTTPX and LangGraph. M5 adds browser recording, Pillow and SMTP. M6 uses Ruff, pytest, Playwright and k6.

Test names refer to the contributing suites. The [execution record](TESTING.md) reports results and fixture boundaries. [Open limitations](KNOWN_ISSUES.md) and [configuration](DEVELOPMENT_SETUP.md) apply to all rows. M1 hosted setup, M3 live model evaluation, M5 hosted media and M6 release gates remain open.

| Milestone | Ticket | Owner | Local status | Files or area | Related checks |
|---|---|---|---|---|---|
| M1 | SET-01 | ALL | BLOCKED | backend/app/main.py, frontend/src/main.tsx, infrastructure, contracts, .github | pending |
| M1 | SET-02 | B | IMPLEMENTED | backend/app/main.py, frontend/src/main.tsx, infrastructure, contracts, .github | test_health, builds |
| M1 | SET-03 | ALL | IMPLEMENTED | backend/app/main.py, frontend/src/main.tsx, infrastructure, contracts, .github | test_health, builds |
| M1 | SET-04 | B | TESTED | backend/app/main.py, frontend/src/main.tsx, infrastructure, contracts, .github | test_health, builds |
| M1 | SET-05 | F | IMPLEMENTED | backend/app/main.py, frontend/src/main.tsx, infrastructure, contracts, .github | test_health, builds |
| M1 | SET-06 | B | IMPLEMENTED | backend/app/main.py, frontend/src/main.tsx, infrastructure, contracts, .github | test_health, builds |
| M1 | SET-07 | B | TESTED | backend/app/main.py, frontend/src/main.tsx, infrastructure, contracts, .github | test_health, builds |
| M1 | SET-08 | ALL | IMPLEMENTED | backend/app/main.py, frontend/src/main.tsx, infrastructure, contracts, .github | test_health, builds |
| M1 | SET-09 | B+F | IMPLEMENTED | backend/app/main.py, frontend/src/main.tsx, infrastructure, contracts, .github | test_health, builds |
| M1 | SET-10 | ALL | IMPLEMENTED | backend/app/main.py, frontend/src/main.tsx, infrastructure, contracts, .github | test_health, builds |
| M1 | SET-11 | ALL | IMPLEMENTED | backend/app/main.py, frontend/src/main.tsx, infrastructure, contracts, .github | test_health, builds |
| M1 | SET-12 | ALL | IN_PROGRESS | backend/app/main.py, frontend/src/main.tsx, infrastructure, contracts, .github | test_health, builds |
| M1 | SET-13 | B | BLOCKED | backend/app/main.py, frontend/src/main.tsx, infrastructure, contracts, .github | pending |
| M1 | SET-14 | B | BLOCKED | backend/app/main.py, frontend/src/main.tsx, infrastructure, contracts, .github | pending |
| M1 | SET-15 | ALL | IMPLEMENTED | backend/app/main.py, frontend/src/main.tsx, infrastructure, contracts, .github | test_health, builds |
| M2 | DB-01 | B | TESTED | backend/migrations, app/core/database.py, app/seed.py | migration round trip, test_cases |
| M2 | DB-02 | B | TESTED | backend/migrations, app/core/database.py, app/seed.py | migration round trip, test_cases |
| M2 | DB-03 | B | TESTED | backend/migrations, app/core/database.py, app/seed.py | migration round trip, test_cases |
| M2 | DB-04 | B | IMPLEMENTED | backend/migrations, app/core/database.py, app/seed.py | migration round trip, test_cases |
| M2 | DB-05 | B | TESTED | backend/migrations, app/core/database.py, app/seed.py | migration round trip, test_cases |
| M2 | DB-06 | B+A | TESTED | backend/migrations, app/core/database.py, app/seed.py | migration round trip, test_cases |
| M2 | DB-07 | B | IN_PROGRESS | backend/migrations, app/core/database.py, app/seed.py | migration round trip, test_cases |
| M2 | DB-08 | B | TESTED | backend/migrations, app/core/database.py, app/seed.py | migration round trip, test_cases |
| M2 | DB-09 | B | IN_PROGRESS | backend/migrations, app/core/database.py, app/seed.py | migration round trip, test_cases |
| M2 | DB-10 | B | IMPLEMENTED | backend/migrations, app/core/database.py, app/seed.py | migration round trip, test_cases |
| M2 | AUTH-01 | B | BLOCKED | app/core/auth.py, app/manage.py, frontend/src/main.tsx | pending |
| M2 | AUTH-02 | B | IMPLEMENTED | app/core/auth.py, app/manage.py, frontend/src/main.tsx | test_security, browser |
| M2 | AUTH-03 | B | TESTED | app/core/auth.py, app/manage.py, frontend/src/main.tsx | test_security, browser |
| M2 | AUTH-04 | B | TESTED | app/core/auth.py, app/manage.py, frontend/src/main.tsx | test_security, browser |
| M2 | AUTH-05 | B | IN_PROGRESS | app/core/auth.py, app/manage.py, frontend/src/main.tsx | test_security, browser |
| M2 | AUTH-06 | B | TESTED | app/core/auth.py, app/manage.py, frontend/src/main.tsx | test_security, browser |
| M2 | AUTH-07 | F | IMPLEMENTED | app/core/auth.py, app/manage.py, frontend/src/main.tsx | test_security, browser |
| M2 | AUTH-08 | B+F | IN_PROGRESS | app/core/auth.py, app/manage.py, frontend/src/main.tsx | test_security, browser |
| M2 | GRV-01 | B | TESTED | app/modules/cases.py, schemas.py, api.py | test_cases, test_security |
| M2 | GRV-02 | B | TESTED | app/modules/cases.py, schemas.py, api.py | test_cases, test_security |
| M2 | GRV-03 | B | TESTED | app/modules/cases.py, schemas.py, api.py | test_cases, test_security |
| M2 | GRV-04 | B | TESTED | app/modules/cases.py, schemas.py, api.py | test_cases, test_security |
| M2 | GRV-05 | B | TESTED | app/modules/cases.py, schemas.py, api.py | test_cases, test_security |
| M2 | GRV-06 | B | TESTED | app/modules/cases.py, schemas.py, api.py | test_cases, test_security |
| M2 | GRV-07 | B | IMPLEMENTED | app/modules/cases.py, schemas.py, api.py | test_cases, test_security |
| M2 | GRV-08 | B | TESTED | app/modules/cases.py, schemas.py, api.py | test_cases, test_security |
| M2 | INC-01 | B | IMPLEMENTED | app/modules/routing.py, api.py | test_cases, test_graph |
| M2 | INC-02 | B | IMPLEMENTED | app/modules/routing.py, api.py | test_cases, test_graph |
| M2 | INC-03 | B | TESTED | app/modules/routing.py, api.py | test_cases, test_graph |
| M2 | INC-04 | B | TESTED | app/modules/routing.py, api.py | test_cases, test_graph |
| M2 | INC-05 | B | IMPLEMENTED | app/modules/routing.py, api.py | test_cases, test_graph |
| M2 | INC-06 | B | TESTED | app/modules/routing.py, api.py | test_cases, test_graph |
| M2 | INC-07 | B | IMPLEMENTED | app/modules/routing.py, api.py | test_cases, test_graph |
| M2 | GEO-01 | F | IMPLEMENTED | frontend/src/pages/Intake.tsx, app/modules/routing.py | browser, test_cases |
| M2 | GEO-02 | F | IMPLEMENTED | frontend/src/pages/Intake.tsx, app/modules/routing.py | browser, test_cases |
| M2 | GEO-03 | B | IMPLEMENTED | frontend/src/pages/Intake.tsx, app/modules/routing.py | browser, test_cases |
| M2 | GEO-04 | B | TESTED | frontend/src/pages/Intake.tsx, app/modules/routing.py | browser, test_cases |
| M2 | UPL-01 | B | BLOCKED | app/modules/media.py, infrastructure/storage.sql | pending |
| M2 | UPL-02 | B | IN_PROGRESS | app/modules/media.py, infrastructure/storage.sql | test_media (mock storage) |
| M2 | UPL-03 | B | IN_PROGRESS | app/modules/media.py, infrastructure/storage.sql | test_media (mock storage) |
| M2 | UPL-04 | F | IN_PROGRESS | app/modules/media.py, infrastructure/storage.sql | test_media (mock storage) |
| M2 | UI-01 | F | IMPLEMENTED | frontend/src/pages, services/api.ts, i18n.ts | browser, lint, build |
| M2 | UI-02 | F | TESTED | frontend/src/pages, services/api.ts, i18n.ts | browser, lint, build |
| M2 | UI-03 | F | TESTED | frontend/src/pages, services/api.ts, i18n.ts | browser, lint, build |
| M2 | UI-04 | F | IMPLEMENTED | frontend/src/pages, services/api.ts, i18n.ts | browser, lint, build |
| M2 | UI-05 | F | IMPLEMENTED | frontend/src/pages, services/api.ts, i18n.ts | browser, lint, build |
| M2 | UI-06 | F | IMPLEMENTED | frontend/src/pages, services/api.ts, i18n.ts | browser, lint, build |
| M2 | UI-07 | B+F | IMPLEMENTED | frontend/src/pages, services/api.ts, i18n.ts | browser, lint, build |
| M2 | UI-08 | ALL | TESTED | frontend/src/pages, services/api.ts, i18n.ts | browser, lint, build |
| M3 | JOB-01 | B | IMPLEMENTED | app/workers/jobs.py, app/modules/common.py | test_broker, test_faults |
| M3 | JOB-02 | B | IMPLEMENTED | app/workers/jobs.py, app/modules/common.py | test_broker, test_faults |
| M3 | JOB-03 | B | IMPLEMENTED | app/workers/jobs.py, app/modules/common.py | test_broker, test_faults |
| M3 | JOB-04 | B | IMPLEMENTED | app/workers/jobs.py, app/modules/common.py | test_broker, test_faults |
| M3 | JOB-05 | B | TESTED | app/workers/jobs.py, app/modules/common.py | test_broker, test_faults |
| M3 | JOB-06 | B | TESTED | app/workers/jobs.py, app/modules/common.py | test_broker, test_faults |
| M3 | JOB-07 | B | IMPLEMENTED | app/workers/jobs.py, app/modules/common.py | test_broker, test_faults |
| M3 | JOB-08 | B | IMPLEMENTED | app/workers/jobs.py, app/modules/common.py | test_broker, test_faults |
| M3 | JOB-09 | B | IN_PROGRESS | app/workers/jobs.py, app/modules/common.py | test_broker, test_faults |
| M3 | JOB-10 | B | IN_PROGRESS | app/workers/jobs.py, app/modules/common.py | test_broker, test_faults |
| M3 | DATA-01 | A | IMPLEMENTED | datasets, app/ai/retrieval.py | generator and import |
| M3 | DATA-02 | A | IN_PROGRESS | datasets, app/ai/retrieval.py | generator and import |
| M3 | DATA-03 | A | IN_PROGRESS | datasets, app/ai/retrieval.py | generator and import |
| M3 | DATA-04 | A | IN_PROGRESS | datasets, app/ai/retrieval.py | generator and import |
| M3 | DATA-05 | A+B | IMPLEMENTED | datasets, app/ai/retrieval.py | generator and import |
| M3 | AI-01 | A | TESTED | app/ai/providers.py, graph.py, evaluate.py | test_faults, test_graph (fixtures) |
| M3 | AI-02 | A | IMPLEMENTED | app/ai/providers.py, graph.py, evaluate.py | test_faults, test_graph (fixtures) |
| M3 | AI-03 | A | BLOCKED | app/ai/providers.py, graph.py, evaluate.py | pending |
| M3 | AI-04 | A | IN_PROGRESS | app/ai/providers.py, graph.py, evaluate.py | test_faults, test_graph (fixtures) |
| M3 | AI-05 | A | TESTED | app/ai/providers.py, graph.py, evaluate.py | test_faults, test_graph (fixtures) |
| M3 | AI-06 | A | IMPLEMENTED | app/ai/providers.py, graph.py, evaluate.py | test_faults, test_graph (fixtures) |
| M3 | AI-07 | A+B | IN_PROGRESS | app/ai/providers.py, graph.py, evaluate.py | test_faults, test_graph (fixtures) |
| M3 | AI-08 | A | IMPLEMENTED | app/ai/providers.py, graph.py, evaluate.py | test_faults, test_graph (fixtures) |
| M3 | AI-09 | A | BLOCKED | app/ai/providers.py, graph.py, evaluate.py | pending |
| M5 | MEDIA-01 | F | IMPLEMENTED | app/modules/media.py, frontend/src/pages/Intake.tsx | test_media (fixtures) |
| M5 | MEDIA-02 | A+B | IMPLEMENTED | app/modules/media.py, frontend/src/pages/Intake.tsx | test_media (fixtures) |
| M5 | MEDIA-03 | F+B | IMPLEMENTED | app/modules/media.py, frontend/src/pages/Intake.tsx | test_media (fixtures) |
| M5 | MEDIA-04 | A | NOT_STARTED | app/modules/media.py, frontend/src/pages/Intake.tsx | pending |
| M5 | MEDIA-05 | A+B | NOT_STARTED | app/modules/media.py, frontend/src/pages/Intake.tsx | pending |
| M5 | MEDIA-06 | A | NOT_STARTED | app/modules/media.py, frontend/src/pages/Intake.tsx | pending |
| M3 | RAG-01 | A | IMPLEMENTED | app/ai/retrieval.py, providers.py | test_graph (fixture vectors) |
| M3 | RAG-02 | A+B | IMPLEMENTED | app/ai/retrieval.py, providers.py | test_graph (fixture vectors) |
| M3 | RAG-03 | A | IMPLEMENTED | app/ai/retrieval.py, providers.py | test_graph (fixture vectors) |
| M3 | RAG-04 | A | IMPLEMENTED | app/ai/retrieval.py, providers.py | test_graph (fixture vectors) |
| M3 | RAG-05 | A | BLOCKED | app/ai/retrieval.py, providers.py | pending |
| M3 | RAG-06 | A+B | IMPLEMENTED | app/ai/retrieval.py, providers.py | test_graph (fixture vectors) |
| M3 | RAG-07 | A | IN_PROGRESS | app/ai/retrieval.py, providers.py | test_graph (fixture vectors) |
| M3 | DUP-01 | B+A | TESTED | app/modules/routing.py, frontend/src/pages/Cases.tsx | test_graph, test_cases |
| M3 | DUP-02 | B | TESTED | app/modules/routing.py, frontend/src/pages/Cases.tsx | test_graph, test_cases |
| M3 | DUP-03 | A | IMPLEMENTED | app/modules/routing.py, frontend/src/pages/Cases.tsx | test_graph, test_cases |
| M3 | DUP-04 | A | IMPLEMENTED | app/modules/routing.py, frontend/src/pages/Cases.tsx | test_graph, test_cases |
| M3 | DUP-05 | A | IN_PROGRESS | app/modules/routing.py, frontend/src/pages/Cases.tsx | test_graph, test_cases |
| M3 | DUP-06 | A+B | TESTED | app/modules/routing.py, frontend/src/pages/Cases.tsx | test_graph, test_cases |
| M3 | DUP-07 | B | IMPLEMENTED | app/modules/routing.py, frontend/src/pages/Cases.tsx | test_graph, test_cases |
| M3 | DUP-08 | B | IMPLEMENTED | app/modules/routing.py, frontend/src/pages/Cases.tsx | test_graph, test_cases |
| M3 | DUP-09 | F | IMPLEMENTED | app/modules/routing.py, frontend/src/pages/Cases.tsx | test_graph, test_cases |
| M4 | POL-01 | B | IMPLEMENTED | app/modules/registry.py, reviews.py, routing.py | test_graph |
| M4 | POL-02 | B | IMPLEMENTED | app/modules/registry.py, reviews.py, routing.py | test_graph |
| M4 | POL-03 | B | TESTED | app/modules/registry.py, reviews.py, routing.py | test_graph |
| M4 | POL-04 | B | IMPLEMENTED | app/modules/registry.py, reviews.py, routing.py | test_graph |
| M4 | POL-05 | B | IMPLEMENTED | app/modules/registry.py, reviews.py, routing.py | test_graph |
| M4 | POL-06 | B | IMPLEMENTED | app/modules/registry.py, reviews.py, routing.py | test_graph |
| M4 | GRAPH-01 | A | IMPLEMENTED | app/ai/graph.py, app/modules/reviews.py | test_graph, browser |
| M4 | GRAPH-02 | A | TESTED | app/ai/graph.py, app/modules/reviews.py | test_graph, browser |
| M4 | GRAPH-03 | A+B | TESTED | app/ai/graph.py, app/modules/reviews.py | test_graph, browser |
| M4 | GRAPH-04 | A+B | IMPLEMENTED | app/ai/graph.py, app/modules/reviews.py | test_graph, browser |
| M4 | GRAPH-05 | A+B | TESTED | app/ai/graph.py, app/modules/reviews.py | test_graph, browser |
| M4 | GRAPH-06 | A+B | IMPLEMENTED | app/ai/graph.py, app/modules/reviews.py | test_graph, browser |
| M4 | REV-01 | B | TESTED | app/modules/reviews.py, frontend/src/pages/Cases.tsx | test_graph, browser |
| M4 | REV-02 | B | TESTED | app/modules/reviews.py, frontend/src/pages/Cases.tsx | test_graph, browser |
| M4 | REV-03 | B | TESTED | app/modules/reviews.py, frontend/src/pages/Cases.tsx | test_graph, browser |
| M4 | REV-04 | A | TESTED | app/modules/reviews.py, frontend/src/pages/Cases.tsx | test_graph, browser |
| M4 | REV-05 | F | TESTED | app/modules/reviews.py, frontend/src/pages/Cases.tsx | test_graph, browser |
| M4 | REV-06 | ALL | IN_PROGRESS | app/modules/reviews.py, frontend/src/pages/Cases.tsx | test_graph, browser |
| M5 | SLA-01 | B | IMPLEMENTED | app/modules/sla.py, routing.py | test_graph |
| M5 | SLA-02 | A | IMPLEMENTED | app/modules/sla.py, routing.py | test_graph |
| M5 | SLA-03 | A | IMPLEMENTED | app/modules/sla.py, routing.py | test_graph |
| M5 | SLA-04 | B | TESTED | app/modules/sla.py, routing.py | test_graph |
| M5 | SLA-05 | F | IMPLEMENTED | app/modules/sla.py, routing.py | test_graph |
| M5 | SLA-06 | A | NOT_STARTED | app/modules/sla.py, routing.py | pending |
| M5 | NOTIF-01 | B | TESTED | app/modules/operations.py, mail.py, app/workers/jobs.py | test_graph, browser |
| M5 | NOTIF-02 | B | IMPLEMENTED | app/modules/operations.py, mail.py, app/workers/jobs.py | test_graph, browser |
| M5 | NOTIF-03 | B | TESTED | app/modules/operations.py, mail.py, app/workers/jobs.py | test_graph, browser |
| M5 | NOTIF-04 | F | IMPLEMENTED | app/modules/operations.py, mail.py, app/workers/jobs.py | test_graph, browser |
| M5 | NOTIF-05 | B | IMPLEMENTED | app/modules/operations.py, mail.py, app/workers/jobs.py | test_graph, browser |
| M5 | ADM-01 | B+F | IN_PROGRESS | app/modules/registry.py, operations.py, frontend/src/pages/Admin.tsx | test_cases, build |
| M5 | ADM-02 | B+F | TESTED | app/modules/registry.py, operations.py, frontend/src/pages/Admin.tsx | test_cases, build |
| M5 | ADM-03 | B | IMPLEMENTED | app/modules/registry.py, operations.py, frontend/src/pages/Admin.tsx | test_cases, build |
| M5 | ADM-04 | F | IMPLEMENTED | app/modules/registry.py, operations.py, frontend/src/pages/Admin.tsx | test_cases, build |
| M5 | ADM-05 | F+B | IMPLEMENTED | app/modules/registry.py, operations.py, frontend/src/pages/Admin.tsx | test_cases, build |
| M6 | TEST-01 | ALL | IMPLEMENTED | backend/tests, tests/e2e | TESTING.md |
| M6 | TEST-02 | B | IN_PROGRESS | backend/tests, tests/e2e | TESTING.md |
| M6 | TEST-03 | B+F | IMPLEMENTED | backend/tests, tests/e2e | TESTING.md |
| M6 | TEST-04 | F | IN_PROGRESS | backend/tests, tests/e2e | TESTING.md |
| M6 | TEST-05 | A | BLOCKED | backend/tests, tests/e2e | pending |
| M6 | TEST-06 | ALL | IN_PROGRESS | backend/tests, tests/e2e | TESTING.md |
| M6 | TEST-07 | B | TESTED | backend/tests, tests/e2e | TESTING.md |
| M6 | SEC-01 | B | IN_PROGRESS | app/core, app/main.py, docs/SECURITY.md | test_security, test_faults |
| M6 | SEC-02 | B | IN_PROGRESS | app/core, app/main.py, docs/SECURITY.md | test_security, test_faults |
| M6 | SEC-03 | B | IN_PROGRESS | app/core, app/main.py, docs/SECURITY.md | test_security, test_faults |
| M6 | SEC-04 | A+B | IN_PROGRESS | app/core, app/main.py, docs/SECURITY.md | test_security, test_faults |
| M6 | SEC-05 | B | IN_PROGRESS | app/core, app/main.py, docs/SECURITY.md | test_security, test_faults |
| M6 | SEC-06 | ALL | IMPLEMENTED | app/core, app/main.py, docs/SECURITY.md | test_security, test_faults |
| M6 | PERF-01 | B | IMPLEMENTED | tests/load, docs/TESTING.md | k6 local mixed bursts |
| M6 | PERF-02 | B | IN_PROGRESS | tests/load, docs/TESTING.md | k6 local mixed bursts |
| M6 | PERF-03 | B | IN_PROGRESS | tests/load, docs/TESTING.md | k6 local mixed bursts |
| M6 | PERF-04 | B | IN_PROGRESS | tests/load, docs/TESTING.md | k6 local mixed bursts |
| M6 | PERF-05 | ALL | BLOCKED | tests/load, docs/TESTING.md | pending |
| Later | DEP-01 | B | NOT_STARTED | backend/Dockerfile, docs/DEPLOYMENT.md | pending |
| Later | DEP-02 | B | IMPLEMENTED | backend/Dockerfile, docs/DEPLOYMENT.md | deferred |
| Later | DEP-03 | B | NOT_STARTED | backend/Dockerfile, docs/DEPLOYMENT.md | pending |
| Later | DEP-04 | B | NOT_STARTED | backend/Dockerfile, docs/DEPLOYMENT.md | pending |
| Later | DEP-05 | B | NOT_STARTED | backend/Dockerfile, docs/DEPLOYMENT.md | pending |
| Later | DEP-06 | F | NOT_STARTED | backend/Dockerfile, docs/DEPLOYMENT.md | pending |
| Later | DEP-07 | B+A | NOT_STARTED | backend/Dockerfile, docs/DEPLOYMENT.md | pending |
| Later | DEP-08 | B | NOT_STARTED | backend/Dockerfile, docs/DEPLOYMENT.md | pending |
| Later | DEP-09 | B | NOT_STARTED | backend/Dockerfile, docs/DEPLOYMENT.md | pending |
| Later | DEP-10 | ALL | NOT_STARTED | backend/Dockerfile, docs/DEPLOYMENT.md | pending |
| Later | DEP-11 | ALL | NOT_STARTED | backend/Dockerfile, docs/DEPLOYMENT.md | pending |
| Optional | EXT-01 | ALL | NOT_STARTED | docs/KNOWN_ISSUES.md | pending |
| Optional | EXT-02 | A+F | NOT_STARTED | docs/KNOWN_ISSUES.md | pending |
| Optional | EXT-03 | A+B | NOT_STARTED | docs/KNOWN_ISSUES.md | pending |
| Optional | EXT-04 | B+F | NOT_STARTED | docs/KNOWN_ISSUES.md | pending |
| Optional | EXT-05 | ALL | NOT_STARTED | docs/KNOWN_ISSUES.md | pending |
| Optional | EXT-06 | B | NOT_STARTED | docs/KNOWN_ISSUES.md | pending |
| Optional | EXT-07 | B | NOT_STARTED | docs/KNOWN_ISSUES.md | pending |
| Optional | EXT-08 | A | NOT_STARTED | docs/KNOWN_ISSUES.md | pending |
| Optional | EXT-09 | F | NOT_STARTED | docs/KNOWN_ISSUES.md | pending |
| Optional | EXT-10 | ALL | NOT_STARTED | docs/KNOWN_ISSUES.md | pending |

## Audit milestone · 26 December 2026

| Area | Status | Evidence |
|---|---|---|
| Local regression | VERIFIED | 63 backend passes, one external skip and one Chrome scenario covering all roles. |
| Schema and grants | VERIFIED | Migrations 004 and 005 applied locally. Temporary application role completed assignment and lacked privileged answer and role-column writes. |
| Policy and privacy | PARTIAL | Stale edits and answers, role revocation and impact floor tested. Unknown dialects and mixed sensitive content remain risks. |
| Retrieval and provider budget | PARTIAL | Semantic fixture index, cached vector, local history matching and Redis limits exercised. No hosted measurements. |
| Workflow and dispatch | VERIFIED | Concurrent duplicate reports, shared lifecycle, one delivery per business event, disputed resolutions and review resumption. |
| Monitoring | PARTIAL | Remaining work and overrun arithmetic, recurrence count and workload tested. No statistical calibration. |
| Remote evaluation | BLOCKED_EXTERNAL | No approved hosted trace URL, production registry or verified hosted integrations. |

The full scope and outstanding work are in [the matrix](PS_COMPLIANCE_MATRIX.md) and [audit report](POST_IMPLEMENTATION_AUDIT.md).

### Handoff completion

The independent audit report and deployment runbook now accompany the original implementation report. Later targeted checks verified configuration preflight, migration head, restricted trace-link settings, localized notification previews and receipt replay. The original full regression and both final load measurements were preserved. The updated [test record](TESTING.md) distinguishes the overlapping reruns. Hosting, live quality measurements and publication of an approved trace are still pending.

## 27 December 2026 · Continuous historical retrieval

Added migration 006, closure-version feedback, eligibility checks and withdrawal in the citizen lifecycle, a leased Celery learning job, model-specific vector reuse and bounded recommendations from the active catalog. Learned evidence remains separate from the imported corpus. The development migration preserved all 30 category and 422 history vectors. No backfill or model retraining was performed. See [the workflow](AI_WORKFLOW.md#learning-from-citizen-confirmed-resolutions).
