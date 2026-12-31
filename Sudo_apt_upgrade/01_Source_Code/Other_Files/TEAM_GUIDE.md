# CivicAI | HackFusion team guide

**Agentic AI Grievance Redressal System**

See [the Member A update](docs/MEMBER_A.md) for migration 009, live policies, chat and escalation. The original guide below records the earlier baseline.

29 December 2026 · Code reviewed at `03b5bd3` · Database migration `006` · Synthetic demonstration only

> **The idea in 30 seconds**
> A resident should be able to describe a problem in their own words, confirm what the system understood and track the outcome. CivicAI uses the municipal service rules, similar past complaints and nearby open incidents to recommend who should act. It can create an authorized assignment, flag a likely delay and ask a human to decide when the evidence is weak. If several people report the same fault, they can keep separate tracking IDs while one officer coordinates the repair.

**Status at handoff.** The local four-role workflow works with synthetic data. The development database has the official catalog and a verified initial vector index. The reviewed configuration requires human approval for routing and linking. The mandatory public trace, hosted deployment and production safeguards remain open. No working public deployment URL is documented.

| If you are… | Start here |
|---|---|
| Explaining the project | [Problem and idea](#problem-and-idea) · [One case from start to finish](#one-case-from-start-to-finish) |
| Running it for the first time | [Local setup](#local-setup) · [Accounts and roster](#accounts-and-roster) |
| Building or debugging | [Architecture](#architecture) · [Technology choices](#technology-choices) · [Code and API map](#code-and-api-map) · [Troubleshooting](#troubleshooting) |
| Preparing for judges | [Demo script](#demo-script) · [Evidence and limits](#evidence-and-limits) · [Submission checklist](#submission-checklist) |

This guide can be read as a standalone file. Relative links to code and supporting documents work when the file is in the repository root. All shell commands assume Bash. Start in the directory containing `README.md`, `backend/` and `frontend/` unless a step says otherwise.

## Problem and idea

The HackFusion brief asks for a grievance service that understands reports, applies official policy, retrieves relevant history, identifies duplicates, anticipates delays, takes authorized action and brings in a human when judgment is required. It also asks for visible evidence of what the AI did. The supplied records and department contacts are synthetic development fixtures.

| Problem experienced by residents or staff | What CivicAI does | What to show |
|---|---|---|
| Residents may not know the department or formal terminology | Accepts multilingual text and optional speech, suggests a category and asks for missing details | Editable draft and citizen confirmation |
| Staff repeat investigations without seeing past work | Searches screened cases and cites prior outcomes | Historical case reference, duration and recommendation |
| Several complaints describe one fault | Compares nearby open incidents, meaning, time and asset IDs | Two tracking IDs tied to one incident and assignment |
| Sensitive reports risk disclosure or inappropriate automation | Applies clearance checks, limits external processing and routes to review | Different views for ordinary and cleared staff |
| Staff discover delays too late | Compares expected work duration and capacity with the official deadline | A preventive warning before a breach |
| A recommendation may never result in action | Records assignments, work orders, updates, feedback and decisions | Officer queue, simulated department receipt, citizen timeline and audit trail |

**What is real in the demo?** Database transactions, access checks, queue processing, assignments, reports, timeline updates and authenticated HTTP calls to a local department simulator. Department contacts, physical repairs, email previews and WhatsApp previews are simulated. Optional SMTP can send opt-in reminders when configured. There is no live government dispatch or WhatsApp transport.

## One case from start to finish

Use this fictional example to explain the whole system. The official catalog maps **C004 — Irregular water supply** to **Water Supply Department**, with **MEDIUM** default priority and a **five-day SLA**. SLA means service-level agreement, the official resolution deadline.

1. **Citizen** enters “Water supply has been irregular for three days in Nanded.” They select or confirm the service and taluka, add a synthetic incident pin and optionally enter the asset ID `DEMO-VALVE-07`. A taluka is the local administrative area.
2. **Intake** checks the text and asks for missing details. The citizen corrects the draft, selects **Confirm and register** and saves the generated tracking ID. Editing creates a new draft version.
3. **Background processing** checks the active catalog, past evidence, possible duplicates, priority, jurisdiction, deadlines and officer availability. The citizen can leave the page after registration.
4. **Reviewer** opens **Reviews**. With automatic routing off, an eligible case still needs a human decision. Approve an unchanged valid proposal or select the correct officer and use **Modify**. Enter a reason. A queued decision is still waiting for the worker. Verify `ASSIGNED`.
5. **Officer** opens **Work queue**, selects **Start**, performs the simulated work and enters “Control valve replaced and supply restored.” They can attach a resolution photo and select **Resolve**.
6. **Citizen** checks the update and selects **Close** if satisfied. They choose a rating and press **Feedback** separately. Feedback can come before or after closure. If the issue persists, they choose **Reopen** and explain why.
7. **Administrator** checks the workload, department receipt, processing activity and learning counts. An eligible case can become evidence for future reviewers.

**If the system has never seen this complaint before**, the official service rules can still identify a department. Weak or absent historical support triggers review. If even the service is unclear, request clarification. A genuinely new service needs an authorized catalog revision. Reviewers cannot create government policy by accepting a model suggestion.

### Roles and permissions

| Role | Main screens and actions | Important boundary |
|---|---|---|
| Citizen | **New report**, **My reports**, **Notifications**. Submit, attach evidence, clarify, rate, close or dispute | Can access their own reports. Staff roles must be granted separately. |
| Reviewer | **Reviews**, **Work queue**. Inspect recommendations, priority, history, duplicates and forecasts | **Approve** keeps the proposal. **Modify** submits edits. **Clarify** requests information. **Reject** returns the case to manual handling. Clearance is required for protected work. |
| Officer | **Work queue**. Check department, capacity, deadlines and evidence. Start and resolve work | Sees assignments to that officer. Department membership alone does not assign a case. |
| Administrator | **Administration**. Monitor counts, workload, recurring incidents, provider failures, delivery receipts and learning jobs. Maintain the officer roster | The active official master controls policy. The dashboard does not grant account roles. Admin status does not automatically confer protected access. |
| Technical operator | Trusted shell and database tools. Configure accounts, role clearance, migrations, catalogs and secrets | An operational responsibility outside the four portal roles. Use separate operator credentials. |

### How to read status

- **Normal path** — `SUBMITTED → TRIAGE → UNDER_REVIEW → ASSIGNED → IN_PROGRESS → RESOLVED → CLOSED`. A permitted automatic assignment may skip human review.
- **Clarification** — `AWAITING_CLARIFICATION` waits for a citizen reply. The case returns to triage with updated input.
- **Dispute** — `REOPENED` detaches the prior assignment and returns to manual handling. A new officer is not automatically selected.
- **Processing status** describes a background job. A successful analysis may correctly leave the case `UNDER_REVIEW`. An HTTP 200 or worker `claimed` log alone does not prove assignment.
- **Grievance vs incident** — a grievance belongs to one citizen. An incident represents shared work. A shared resolution updates linked reports, while each citizen can independently close, dispute or rate their own report.

## Architecture

The portal calls FastAPI. PostgreSQL holds the authoritative state. The API saves a confirmed grievance and its background event together. A publisher passes pending events to Celery through Redis. This lets a citizen obtain a tracking ID before analysis finishes. Workers validate permissions and versions again when performing an action.

```mermaid
flowchart TD
    Portal["React portal · four roles"] --> Auth["Supabase Auth"]
    Portal --> API["FastAPI · token and permission checks"]
    API --> Intake["Intake graph · editable draft"]
    Intake --> DB[("PostgreSQL · PostGIS · pgvector")]
    API --> DB
    API --> Storage["Private evidence storage"]
    DB --> Publisher["Outbox publisher"]
    Publisher --> Redis["Redis broker"]
    Beat["Celery Beat"] --> Redis
    Redis --> Worker["Celery workers · processing and monitoring graphs"]
    Worker --> DB
    Worker --> Receiver["Authenticated mock department"]
    Worker --> Providers["Gemini and Groq"]
    Intake --> Providers
    Worker -.-> Trace["Optional Langfuse traces"]
    API -.-> Trace
```

**Three LangGraph workflows** handle intake, post-confirmation processing and periodic deadline monitoring. A separate background job handles learning. The six agents are software specialists that share the backend and worker processes. Several decisions use deterministic policy or statistics. The system does not need six model subscriptions.

### The six agents

| Specialist | Job and output | Main implementation under `backend/app/` |
|---|---|---|
| 1. Intake | Detect language and sensitivity, match services, gather missing fields and prepare a versioned draft | `ai/intake.py`, `ai/classification.py` |
| 2. Case Memory | Rank relevant cases and return references, recorded outcomes, durations and a suggested approach | `ai/agents.py`, `ai/retrieval.py`, `ai/learning.py` |
| 3. Duplicate Intelligence | Compare open incidents using location, asset, recency and meaning. Return candidate incidents | `ai/agents.py`, `modules/routing.py` |
| 4. Decision and Policy | Apply service rules, priority floor, jurisdiction, available capacity and review requirements | `ai/agents.py`, `modules/priority.py`, `modules/registry.py` |
| 5. Predictive Intelligence | Estimate duration, check risk and schedule warnings or escalations | `ai/monitor.py`, `modules/sla.py` |
| 6. Action Execution | Revalidate the decision and commit an assignment, review request or eligible information response. Queue side effects | `ai/agents.py`, `modules/reviews.py`, `modules/routing.py`, `modules/dispatch.py` |

LangGraph saves checkpoints in PostgreSQL when a case waits for a human. A review decision queues a resume event. The worker checks the current reviewer, case version, roster and policy before acting. If conditions changed, the case may return to review with a new reason. The language model has no direct SQL or role-management access.

### What runs automatically?

The reviewed development configuration enables AI and continuous learning. The sample environment starts with AI off. Check your own configuration with `python -m app.preflight` from the backend environment.

| Setting | Reviewed state | Effect |
|---|---|---|
| `AI_ENABLED` | On | Enables background AI analysis. Optional external draft assistance still follows the citizen's choice and privacy checks. |
| `AUTO_ROUTE` | Off | A reviewer normally authorizes assignment. Enabling this allows only eligible routine cases through the automatic route. |
| `AUTO_LINK` | Off | Reviewers choose whether to share an incident. Strict automatic matching also needs a permitted route. |
| `AUTO_RESOLUTION` | Off | A narrow informational case can propose a resolution only with an allowlisted category and a trusted, version-matched answer. No external registry is connected. |
| `LEARN_FROM_CLOSURES` | On | With AI enabled, qualifying closures can enter Case Memory. |
| `LANGFUSE_ENABLED` | Off | Hosted tracing and a public judge link remain pending. |

**Routing rules.** A routine automatic route needs a current policy, valid jurisdiction, sufficient category confidence and curated historical support, a suitable priority, an available officer and applicable location checks. An urgency signal or a reported impact of at least 50 people prompts review under the default settings. A policy minimum prevents priority downgrades. Do not lower thresholds just to make a demo pass.

**Duplicate rules.** The default search considers compatible assets and open incidents in the same category within 75 metres and 30 days. The score weights semantic similarity 55%, proximity 25%, category 10% and recency 10%. Automatic linking adds stronger checks on the asset, age, distance, match count and location accuracy. A nearby pin alone does not prove two reports are the same.

**Forecasting.** With at least five qualifying historical samples, the system adjusts the lower and upper quartiles of resolution time by `1 + 0.5 × workload fraction`. An upper estimate of 44 hours at 80% workload becomes 61.6 hours. For a 48-hour SLA this indicates risk. The official deadline is unchanged. Fewer samples produce “insufficient data.” The default scan runs every 60 seconds. An elapsed fraction of 80%, high risk or at least 95% workload can trigger a preventive warning. This is a statistical heuristic, not a trained prediction model.

## Data and continuous learning

### Official inputs

The files live in [datasets/official](datasets/official). The loader validates relationships, flags, dates and service rules before activating a revision. Use the supplied CSV files rather than hardcoding department names or category mappings in code.

| File | Imported | Purpose |
|---|---:|---|
| `department_directory.csv` | 20 departments | Service scope, talukas and simulated contact channels |
| `grievance_category_master.csv` | 30 categories | Authoritative service, department, priority, SLA and protection rules |
| `mock_grievance_history.csv` | 800 historical records | Synthetic outcomes, durations, references and past patterns |

**Last verified development index** — 30 category vectors plus 422 eligible historical vectors, all 768-dimensional. The historical subset passed privacy screening and had a qualifying resolved or closed outcome with a positive duration. The other records remain represented in the import. The 452-vector count is specific to our chosen implementation and dataset. A fresh database starts without those vectors.

**Retrieval-augmented generation (RAG)** means looking up evidence to support an answer or recommendation. CivicAI combines pgvector cosine similarity and PostgreSQL text search within the active organization, category and catalog. The default historical similarity threshold is 0.65. This score is not a probability. The result can cite up to five examples, including at most two learned examples. A historical repair is a lead to investigate, never proof of today's cause.

### How closed cases become evidence

1. An assigned officer resolves the case with a work note. The citizen closes it and submits 4 or 5 stars for that resolution. A rating alone is insufficient.
2. The API checks the active policy, officer and citizen identities, elapsed time, resolution version and sensitivity. Protected cases, automated answers and linked reports without their own qualifying note are excluded.
3. The worker revalidates eligibility. It builds the embedding input from the service label and recognized issue terms. It can reuse an identical ready vector in the same model space. Raw reports, officer prose, feedback, files and precise locations are excluded from this learning request.
4. The worker rechecks eligibility after the external call. Future searches can cite a `LOCAL-` reference with duration and selected work topics. These examples are advisory. Curated evidence still controls autonomous routing and SLA estimates.
5. Reopening, lowering the rating below four or adding flagged feedback withdraws the derived entry from future searches. Prior audit snapshots remain. The admin dashboard shows queued, indexed and failed counts.

This expands the search index without retraining Gemini. The first migration check found zero learned entries. No automatic backfill was performed. A restricted vocabulary limits how much detail the new examples preserve.

## Technology choices

| Technology | Where it runs | Why the team chose it |
|---|---|---|
| React 19, TypeScript, Vite | `frontend/src` and frontend build | Component-based screens, typed API data and fast local development |
| React Router, TanStack Query | `main.tsx`, `services/api.ts` | Role-dependent navigation, request caching and periodic refresh |
| React Hook Form, Zod | `pages/Intake.tsx` | Manage the editable report and catch invalid input before submission |
| Tailwind CSS, CSS, Radix Slot, Lucide, Recharts | Shared controls, styling and administration | Consistent controls, icons, responsive layouts and operational charts |
| i18next, react-i18next | `frontend/src/i18n.ts` | English, Hindi and Marathi interface strings. Some staff text remains English. |
| Leaflet, React Leaflet, OpenStreetMap, browser Geolocation | Map and pin picker | Let the citizen identify the incident location and check device accuracy |
| MediaRecorder, Pillow, Supabase Storage | Browser capture, `modules/media.py` | Audio recording, image validation and private evidence storage |
| Python, FastAPI, Uvicorn, Pydantic | `backend/app/main.py`, API routes and schemas | Typed requests, structured responses, validation and OpenAPI documentation |
| Supabase Auth, Supabase JS, PyJWT | Browser sign-in and `core/auth.py` | Issue sessions, validate signed tokens and map identities to application roles |
| PostgreSQL, SQLAlchemy, Psycopg, Alembic | `core/database.py` and `backend/migrations` | Durable transactions, locking, connection management and versioned schema changes |
| PostGIS and pgvector | Incident coordinates and stored embeddings | Measure distances in metres and retrieve text with similar meaning |
| LangGraph and PostgreSQL checkpointer | `ai/graph.py`, `ai/intake.py`, `ai/monitor.py` | Branch workflows, persist state and resume after review |
| Lingua, RapidFuzz, Presidio patterns, regular expressions | Intake and privacy screening | Detect languages, compare wording and mask selected identifiers locally |
| Gemini `gemini-flash-latest` and `gemini-embedding-001` | `ai/providers.py` | Primary text analysis and 768-dimensional semantic vectors |
| Groq `openai/gpt-oss-120b` and `whisper-large-v3` | Configured fallback and speech endpoints | Alternative text analysis and consent-based speech transcription. No embedding fallback. |
| Celery, Redis, Celery Beat | `workers/jobs.py`, `ai/budget.py` | Run asynchronous jobs, schedule checks, share rate limits and coordinate retries |
| HTTPX, Structlog, Langfuse SDK | Provider and department calls, logs and `ai/telemetry.py` | Bound external requests, correlate events and export selected trace fields |
| uv, npm, Docker Compose | Lockfiles, scripts and test containers | Reproduce dependency sets and isolate PostgreSQL and Redis for testing |
| Pytest, Playwright, Chrome, Ruff, ESLint, Prettier | Backend, browser and source checks | Test transitions, access restrictions and real browser interactions, and keep code consistent |

See [frontend dependencies](frontend/package.json) and [backend dependencies](backend/pyproject.toml) for exact package declarations. Model names above describe the reviewed environment. Confirm availability and quotas in the chosen provider accounts before live testing.

## Local setup

**Choose one path.** Use test data only. A shared development database already has its own users and vectors. Do not point automated tests at it or run multiple independent publishers against it.

### A. No provider credentials — automated walkthrough

Requirements for a Linux development machine are Bash, Python 3.13 or 3.14, `uv`, Node.js 22.12+, npm, Docker Compose and Google Chrome. The first run downloads dependencies and container images. Check that local ports 6379, 55439, 15173 and 18111 are available. Stop any conflicting local development stack first.

```bash
./infrastructure/check.sh
```

This runs lint, build, migrations, backend tests and a headless browser sequence. It uses a disposable `civic_test` database, synthetic identities and deterministic providers. **The tests truncate their fixture tables.** The script does not create permanent accounts or leave a test login available in the normal portal.

### B. Interactive portal — configured development project

1. Get access to the team's repository and approved synthetic Supabase project. Ask the operator for the connection settings privately. For a new project, enable email/password sign-in, an asymmetric JWT signing key, local redirects and PostgreSQL support for PostGIS and vector. Review [storage.sql](infrastructure/storage.sql) before setting up private evidence storage.
2. From the repository root, create only missing configuration files.

```bash
test -f .env || cp .env.example .env
test -f frontend/.env || cp frontend/.env.example frontend/.env
```

3. Fill in the appropriate settings. The sample files contain the full list. Do not commit credentials or paste them into the team chat.

| Location | Settings to check |
|---|---|
| Root `.env` | `DATABASE_URL` with a session-compatible PostgreSQL connection, optional owner `MIGRATION_DATABASE_URL`, `REDIS_URL`, stable `ORG_ID`, `SUPABASE_URL`, `ALLOWED_ORIGINS` |
| Private uploads | Backend-only `STORAGE_SERVICE_CREDENTIAL` and a private evidence bucket |
| `frontend/.env` | Matching `VITE_SUPABASE_URL`, public `VITE_SUPABASE_PUBLIC_KEY` and `VITE_API_URL=http://localhost:8000`. Do not append `/api/v1`. |
| Live AI, only when authorized | `AI_ENABLED`, `GEMINI_API_KEY`, `GEMINI_MODEL`, `EMBEDDING_MODEL`, fallback and speech settings from [the sample](.env.example) |
| Optional operations | `LANGFUSE_*`, `JUDGE_TRACE_URL`, `SMTP_*` and a shared private `MOCK_TOKEN` for independently launched processes |

4. Check the configuration. The first preflight reports presence without printing secrets. It cannot establish that a credential works.

```bash
(cd backend && uv sync --frozen && uv run python -m app.preflight)
```

5. **Existing team database** — check the schema and active catalog read-only. Expect version and head `006`, 30 categories and the model-specific counts described above. A different model has a different vector space. If a shared database needs changes, coordinate them with the operator first.

```bash
(cd backend && uv run python -m app.preflight --database)
```

6. **New or intentionally upgraded development database only** — the operator verifies the target and takes a restorable backup first. These commands change the database. Run with an owner connection for setup. Skip the import if the correct revision is already active.

```bash
(
  set -e
  cd backend
  uv run alembic upgrade head
  uv run python -m app.catalog validate
  uv run python -m app.catalog import
  uv run python -m app.ai.graph
  uv run python -m app.preflight --database
)
```

7. Run the combined launcher from the repository root. It installs frontend dependencies, starts Redis, repeats migration and checkpoint setup, and starts Vite, the API, Celery worker, Beat and publisher. **It can modify the configured database.** Use it only on an approved development target. Without an official catalog, the seed falls back to eight legacy categories.

```bash
./infrastructure/dev.sh
```

8. Open [the portal](http://localhost:5173) and [interactive API docs](http://localhost:8000/docs). In another terminal run `./infrastructure/smoke.sh`. Inspect the response body of `/health/ready` for both database and queue readiness. Stop the launcher with Ctrl+C. Redis stays up until you run `docker compose -f docker-compose.dev.yml stop redis`.

**Manual demo without AI quota.** In the same shell, export these values **before** starting the launcher. This still uses the configured database and Supabase login. Reviewers use manual triage. The AI workflow and automated learning will be off. Open a fresh shell to restore the normal environment.

```bash
export AI_ENABLED=false AUTO_ROUTE=false AUTO_LINK=false AUTO_RESOLUTION=false
export FALLBACK_ENABLED=false SPEECH_API_KEY='' SMTP_HOST='' LANGFUSE_ENABLED=false
```

**Embeddings.** There is no need to regenerate the shared index after copying the source or moving the API. For a fresh or incomplete approved model space, the operator can run `uv run python -m app.catalog embed --limit 10` from `backend/`. This sends up to ten missing inputs to Gemini and consumes quota. Check counts first. Labels are indexed before eligible history. A partial label index disables semantic category selection.

## Accounts and roster

Use separate browser profiles. Prepare two citizens for the duplicate demo plus a reviewer, officer and admin. Register and sign in once with each account so the application creates organization membership. New accounts are citizens. Find each staff UID in Supabase Authentication → Users.

Only a trusted operator runs the following from `backend/`. Replace the quoted placeholders with the actual staff UUIDs. Grant restricted clearance only to designated users.

```bash
uv run python -m app.manage 'REVIEWER_UUID' reviewer --restricted
uv run python -m app.manage 'OFFICER_UUID' officer
uv run python -m app.manage 'ADMIN_UUID' admin
```

- Changing a role replaces the previous role for that organization. Leave the citizen accounts unchanged. Refresh or sign in again after a change.
- In **Administration → Officer roster**, enter the officer UID, select **Water Supply Department**, set positive capacity, check **Available** and save. Confirm the officer sees the correct department. Use a separate officer for another department as needed.
- The official waste categories use **Sanitation Department**. The legacy label `Sanitation` does not match. Check the roster after every catalog change.
- A protected assignment requires an eligible cleared officer in the right department. A cleared reviewer alone can demonstrate the clarification path. The operator can use `uv run python -m app.manage 'CLEARED_OFFICER_UUID' officer --restricted` for a separately authorized account.

## Code and API map

| Work area | Start here |
|---|---|
| Login, routes and navigation | [main.tsx](frontend/src/main.tsx), [API client](frontend/src/services/api.ts), [translations](frontend/src/i18n.ts) |
| Citizen form and GPS | [Intake.tsx](frontend/src/pages/Intake.tsx), [useLocationFix.ts](frontend/src/components/useLocationFix.ts) |
| Queue, decisions, timeline and notifications | [Cases.tsx](frontend/src/pages/Cases.tsx), [cases.py](backend/app/modules/cases.py), [reviews.py](backend/app/modules/reviews.py) |
| Operations and staffing | [Admin.tsx](frontend/src/pages/Admin.tsx), [operations.py](backend/app/modules/operations.py), [registry.py](backend/app/modules/registry.py) |
| Agent state and evidence | [graph.py](backend/app/ai/graph.py), [agents.py](backend/app/ai/agents.py), [learning.py](backend/app/ai/learning.py) |
| Worker, scheduler and simulated delivery | [jobs.py](backend/app/workers/jobs.py), [monitor.py](backend/app/ai/monitor.py), [dispatch.py](backend/app/modules/dispatch.py) |
| Persistence and accounts | [migrations](backend/migrations/versions), [catalog.py](backend/app/catalog.py), [manage.py](backend/app/manage.py), [config.py](backend/app/core/config.py) |
| Regression and browser tests | [backend tests](backend/tests), [four-role scenario](tests/e2e/test_browser.py), [load harness](tests/load/audit.py) |

### API conventions

Application routes below use `/api/v1` and the signed-in user's bearer token. The frontend handles authentication. Use the [OpenAPI contract](contracts/openapi.json) for request shapes. The UUID in a route differs from the readable tracking ID.

| Operation | Method and relative path |
|---|---|
| Identify account and list services | `GET /me`, `GET /catalog` |
| Create or edit a draft, then confirm | `POST /drafts`, `POST /drafts/{id}/confirm` |
| Queue and detail | `GET /grievances/me`, `GET /grievances/{id}` |
| Change a case | `POST /grievances/{id}/actions` with current version |
| Human decision | `GET /reviews`, `POST /reviews/{id}/decision` with reason and version |
| Departments, officers and workload | `GET /departments`, `POST /admin/officers`, `GET /analytics/overview` |
| Delivery and notification history | `GET /deliveries`, `GET /notifications` |
| Evidence | `POST /uploads/sign`, `PUT /uploads/{id}`, `GET /uploads/{id}` |

Use the draft flow for the official catalog. Direct `POST /grievances` belongs to the legacy flow. Health checks are outside the versioned prefix. `/mock-api/work-orders` is an internal authenticated receiver.

**Where state lives.** PostgreSQL keeps memberships and officer profiles, versioned drafts, grievances, assignments, shared incidents, timeline events, reviews, feedback and deadlines. Official catalogs and vector tables are separate from `learned_cases`. The outbox, processed-action records and receipts support retries and replay protection. LangGraph checkpoints preserve paused work. Redis coordinates jobs and rate limits. Evidence binaries use private storage.

## Privacy and reliability

- **Synthetic data only.** Never share live credentials, database dumps, raw transcripts, private storage links, screenshots containing personal data or real citizen reports. Only public settings belong in `VITE_*` variables.
- **Restricted handling** requests limited staff access for sensitive issues. Identity hiding is an additional policy that masks the narrative and other identifying evidence from staff. Cleared reviewers may have limited context and can request clarification. Screening can miss sensitive language.
- **Recording** stays local until transcription or submission for review. Transcription consent sends audio to an external speech service before the text can be screened. Use a fictional recording. For sensitive cases use text and enable restricted handling first. Removing a clip cannot recall audio already sent.
- **Location** comes from the browser. The picker waits for a device accuracy estimate of 100 metres or better. Manually check the incident pin. A declared taluka is not verified against authoritative boundary polygons. External map tiles are hidden on protected reports.
- **Authorization** is enforced on the backend through token validation, organization membership, ownership and clearance. Version checks, row locks, unique event keys and receipt checks mitigate duplicate actions. A previous decision can become stale.
- **Traces** must be reviewed before sharing. Look for raw complaints, names, location, credentials and SDK-added attributes. Share only an approved synthetic trace. Setting a URL in the admin configuration does not publish it.

## Demo script

HackFusion asks for a working system, source, public trace, approximately **2–5 minutes of video**, and evidence of real authorized backend operations. Rehearse the following sequence in a dedicated synthetic environment. The approximate timings total four minutes.

| Time | Presenter action | Evidence to capture |
|---|---|---|
| 0:00–0:25 | Explain the resident's problem and the distinction between a report and shared work | Citizen form, language selector and service choices |
| 0:25–1:25 | **Routine case.** Use C004, Nanded, a confirmed pin, a staffed department and a unique demo asset. Confirm the draft. | Tracking ID, similar cases, policy, assignment, officer queue, receipt and `AI_SYSTEM` audit. Show the actual decision path. |
| 1:25–2:10 | **Sensitive case.** Use C030, a fictional confidential medical-service access concern. Compare ordinary and cleared review access. Request clarification. | Hidden identity, authorized review, reason, citizen timeline and no automatic closure |
| 2:10–3:15 | **Duplicate and delay.** While the first incident is still open, submit another report from a second citizen using the same asset and pin. Try “पानी की आपूर्ति अनियमित है”. Review the match and link to the active officer if appropriate. | Two tracking IDs, one incident and assignment. Show the accelerated test's pre-deadline warning and receipt, clearly labelled as test evidence. |
| 3:15–4:00 | Start and resolve the shared job. Close the primary report and separately submit a qualifying rating. Show operations and the approved trace. | Individual timelines, learning counts, execution evidence and trace access |

**Autonomous demo prerequisite.** The standard reviewed configuration uses human approval. To demonstrate autonomous routing, the operator must explicitly enable `AUTO_ROUTE=true` for an approved synthetic run with AI, current vectors and an eligible officer. Restart API and workers. Use an unambiguous routine complaint with adequate historical support. Verify the assignment occurred before any human decision. If the case goes to review, show the real reason and label the flow assisted. Restore the intended settings afterwards.

For duplicate linking with `AUTO_LINK=false`, choose the active incident and its officer, supply a reason and use **Modify**. Use [the work-order and duplicate tests](backend/tests/test_agents.py) for accelerated evidence. Do not edit real deadlines to stage a warning. The existing 126-second local recording predates the latest interface and learning changes.

### Questions judges may ask

| Question | Short answer |
|---|---|
| What makes it agentic? | The workflow retrieves evidence, branches on risk, can pause for review, resumes with fresh checks and executes permitted database and HTTP operations. |
| Can a model assign anyone it wants? | The backend validates department, policy, version, clearance, workload and authorization before writing. |
| What if Gemini fails? | Configured text analysis can fall back to Groq. Missing vector support can require human review. Check provider attempts separately from final workflow status. |
| What if the AI is wrong? | Citizens can edit before confirming. Reviewers can change the route or ask for clarification. Citizens can dispute a reported resolution. |
| Can we prove a repair happened? | The system records officer evidence and citizen feedback. Independent physical verification remains outside the demo. |
| Does the system retrain itself? | It adds screened, revocable examples to the search index. Provider model weights do not change. |

## Evidence and limits

These are recorded engineering results from 26–27 December 2026. This guide does not claim a fresh full run or a production benchmark.

| Check | Recorded evidence | Limit |
|---|---|---|
| Backend | 80 passed, one opt-in live provider test skipped. Includes 14 learning checks. | Learning tests used fixture embeddings. Do not add the 14 again. |
| Four-role browser scenario | Passed in Chrome, including rating selection and admin learning counts | Uses local signed identities and test providers. Real microphone and hosted login need separate verification. |
| Development vector corpus | 452 valid vectors. A known case matched itself at 1.0. A controlled weak query returned no precedent. | Demonstrates storage and lookup. Independent retrieval relevance remains unmeasured. |
| Offline classification | 667 correct suggestions, 133 abstentions and no observed wrong suggestions on 800 synthetic descriptions. All 127 protected descriptions flagged, plus 17 routine descriptions. | 83.38% suggestion coverage. Repeated templates make this unsuitable as a real-world accuracy claim. |
| Local load | 192 burst and 480 paced requests completed with zero observed errors. Paced draft and confirmation p95 were 184.46 ms and 146.62 ms. | In-process API, direct task calls and fixture AI. Excludes hosted network and provider latency. |
| Observability | Installed Langfuse SDK exported correlated, filtered spans to an in-memory sink. | Hosted ingestion and signed-out public access are unverified. |

Detailed evidence is in [Testing](docs/TESTING.md), [Performance](docs/PERFORMANCE.md), [Security](docs/SECURITY.md) and the [compliance matrix](docs/PS_COMPLIANCE_MATRIX.md). The [earlier audit](docs/POST_IMPLEMENTATION_AUDIT.md) predates migration 006. Use the newer testing and database sections for current counts.

## Troubleshooting

| Symptom | First checks |
|---|---|
| Only eight services or no draft review | Check the active catalog and organization. The official snapshot has 30 categories. Do not import into an unknown database. |
| Wrong dashboard after login | Check `GET /me`, confirm the operator updated the intended UUID and sign in again. Use separate browser profiles. |
| “No membership” from the role command | Sign in to the portal once with that account and verify both environments use the same Supabase project. |
| Empty officer queue | Check the exact active department, account role, clearance, availability, capacity and case assignment. `UNDER_REVIEW` has no assigned work yet. |
| Approved but still under review | Read the newest review reason. The officer or policy may have changed. Use **Modify** for an edited route. Confirm publisher, Redis and worker are running. |
| Stuck at queued or retrying | Inspect `/health/ready`, Celery output, pending events and provider timeouts. Avoid submitting another complaint to retry the first. |
| Location looks wrong | Allow precise location in browser and OS settings. Use HTTPS or localhost. Reposition the pin or enter both coordinates manually. |
| No learned example | Check official policy, closure, current rating, sensitivity, resolution note, both learning flags and worker activity. Reopening or a low score removes it. |
| No trace or departmental receipt | Check trace credentials and consent to share. For dispatch, verify a routine eligible case, a shared mock token and worker access to the receiver on loopback. |

## Deployment plan

The intended split is **Vercel** for the React portal, **Oracle VM** for the API, workers, publisher, one Beat scheduler and private Redis, and **Supabase** for authentication, PostgreSQL and evidence storage. Current source is suitable for a staging exercise. Oracle ARM64 operation, public deployment and recovery have not been verified.

1. Test the backend image on the target architecture. Configure a supervised service stack, persistent Redis, restart policies, health checks, logs and a writable Beat schedule. The development Compose file is for local services.
2. Run migrations with an operator account. Reapply [runtime grants](infrastructure/grants.sql) for split roles. Verify migration 006, vector counts and permission boundaries. The old receipt constraint still needs operator validation after confirming zero orphans.
3. Keep database, Redis, admin infrastructure and internal receiver private. Terminate HTTPS at the proxy. The mock dispatcher calls `127.0.0.1:8000`, so the API and worker need compatible networking and the same private token. Separate container loopbacks cannot reach one another by default. For separate hosts, use an https `DISPATCH_URL` and list its host name in `DISPATCH_ALLOWED_HOSTS`.
4. Configure exact frontend origins, Supabase redirects and the HTTPS API origin. Rebuild the frontend. Never copy a developer's private environment into a public build.
5. Verify sign-in, upload isolation, all four roles, worker restarts, replay, provider failure handling, backups and restoration in staging. Use [Deployment](docs/DEPLOYMENT.md) for the operator sequence.

## Submission checklist

**Recommended division of work.** These are suggested responsibilities. Assign a named teammate and attach evidence when each item is complete.

| Priority | Suggested lead | Done when |
|---|---|---|
| P0 · Public trace | AI and observability | Configure Langfuse host, keys and tracing. Run a synthetic case, inspect all spans, share the approved trace, test signed out, set `JUDGE_TRACE_URL` and include the link in the submission. [Trace checklist](docs/OBSERVABILITY.md) |
| P0 · Three scenarios | Backend and demo | Staff the official departments. Capture one genuinely autonomous routine route, protected review and shared work with preventive escalation. Verify the resulting database changes and HTTP receipts. |
| P0 · Live integrations | AI and QA | Verify multilingual speech with consent, text fallback, hosted auth, private evidence access and one eligible learning cycle. Record which steps used fixtures. |
| P0 · Submission package | Presentation and QA | Confirm judge access to the source, include setup instructions, a current 2–5 minute video and public trace, and test the full presentation from a clean browser. |
| P1 · Staging | Infrastructure | Validate the Oracle/Vercel configuration above, network isolation, process supervision, migration state and a tested recovery path. |
| P1 · Accuracy and reliability | QA and backend | Measure unseen multilingual cases, duplicates and false positives. Exercise process termination, long-running queues, provider costs and stale assignments. |
| Before a real pilot | Product, security and operations | Review data handling, retention, media scanning, accessibility, translations, independent security testing, geographic boundaries, authoritative information sources and real department integrations. |

The supplied HackFusion scoring weights are **20% problem understanding, 20% technical quality, 15% innovation, 15% feasibility, 10% security and responsible AI, 10% accessibility and inclusion, and 10% observability and demonstration**. Show evidence for each. A successful local demo does not establish production readiness.

## Further reading

- [HackFusion](https://hackfusion.in/) and the team-supplied problem statement, especially sections 3, 5, 8 and 11–13.
- [Demo guide](docs/DEMO_GUIDE.md) · [Multi-agent architecture](docs/MULTI_AGENT_ARCHITECTURE.md) · [AI workflow and learning](docs/AI_WORKFLOW.md)
- [Database](docs/DATABASE.md) · [API](docs/API.md) · [Open issues](docs/KNOWN_ISSUES.md) · [Implementation progress](docs/IMPLEMENTATION_PROGRESS.md)
