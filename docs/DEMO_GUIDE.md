# Local setup, dataset ingestion and demo

Use synthetic records in a dedicated development project. Preserve the existing `.env` and `frontend/.env`. See [development setup](DEVELOPMENT_SETUP.md) for Supabase JWT, storage and membership requirements. The commands below use Bash from the repository root. Use an operator connection for migration, catalog import and checkpoint setup. Back up a populated database first. Migration 002 requires restoring a reviewed backup for rollback.

```bash
docker compose -f docker-compose.dev.yml up -d --wait redis
(cd frontend && npm ci)
cd backend
uv sync --frozen
uv run alembic upgrade head
uv run python -m app.catalog validate
uv run python -m app.catalog import
uv run python -m app.ai.graph
cd ..
./infrastructure/dev.sh
```

The final command starts all processes and repeats installation and migrations. Seed skips its legacy examples when an official catalog is active. Open http://localhost:5173 and http://localhost:8000/docs. The existing app without an active import still uses its original eight categories. Do not use the old example departments for the official flow.

## Dataset and provider configuration

The loader expects `department_directory.csv`, `grievance_category_master.csv` and `mock_grievance_history.csv` in `datasets/official`. To switch snapshots, append `--root /absolute/path` to validate and import. Only synthetic demo origins and mock contacts are accepted. The parser checks IDs, dates, flags, foreign references and SLAs before a transaction. Repeating a known revision skips it, including inactive revisions. A fresh import changes routing for the organization and requires reviewing the roster. The historical portion of the index includes only screened positive-duration resolved or closed rows. CSV assignees are descriptive labels.

For hosted embeddings use an approved development Gemini key and embedding model that returns 768 dimensions. The following explicit command sends the next batch of screened synthetic records to the configured service. It can consume paid quota. Repeat until zero indexed. A changed model gets a separate vector space.

```bash
cd backend
uv run python -m app.catalog embed --limit 10
```

Set `AI_ENABLED=true` for analysis. Missing vectors send cases to review. Configure `GEMINI_MODEL` for optional classification. `AUTO_ROUTE`, `AUTO_LINK` and `AUTO_RESOLUTION` are independent, disabled by default. Enable only in a validated synthetic project. The combined launcher creates a temporary private loopback credential when none is supplied. For independent processes set the same private `MOCK_TOKEN` of at least 24 random characters for the worker and API. Keep SMTP disabled for simulation. Restart after changes. Restricted cases must avoid external transcription. Voice users should avoid speaking personal information.

For separate processes start each line in a different terminal from the repository root after setup, with Redis running. Do not duplicate the combined launcher.

```bash
(cd backend && uv run uvicorn app.main:app --no-access-log)
(cd backend && uv run celery -A app.workers.jobs:app worker -Q ai,maintenance,notifications --concurrency=2 --loglevel=WARNING)
(cd backend && uv run celery -A app.workers.jobs:app beat --loglevel=WARNING)
(cd backend && uv run python -m app.workers.jobs)
(cd frontend && npm run dev)
```

## Role walkthrough

1. Sign in once with separate synthetic users. From backend, replace the UUID placeholders in the operator commands. Keep two citizens for duplicate tests.
```bash
uv run python -m app.manage REVIEWER_UUID reviewer --restricted
uv run python -m app.manage OFFICER_UUID officer
uv run python -m app.manage ADMIN_UUID admin
```
2. Admin opens Administration, checks C004 and registers the officer against Water Supply Department with positive capacity. Use separately cleared officers for protected categories.
3. Citizen enters “Irregular water supply”, selects Nanded, confirms a map pin and reviews the draft. Editing refreshes the version. Confirm and retain the tracking ID. With policy and history checks met, verify assignment and the delivery receipt. Otherwise inspect Reviews.
4. Submit a synthetic C030 complaint. Only a cleared reviewer can request clarification or provide an authorized route. Reviewers can modify, approve or return a proposal to manual handling. Check the citizen timeline after resumption.
5. Repeat C004 as a different citizen at the same pin. Inspect duplicate evidence. With auto-link off, select the active incident and its officer through review. The officer starts and resolves the work. Each citizen can confirm, dispute and rate separately.
6. Admin inspects workload, recurrence and simulated deliveries. The replay below exercises pre-deadline escalation using an accelerated fixture without changing development deadlines.

## Reproduce the automated demonstration

Use an isolated machine with Docker Compose, uv, Node, Chrome and free ports 6379, 55439, 8000, 18111 and 15173. Tests truncate the disposable civic_test database. Keep the development API stopped. Run from the repository root.

```bash
export DEMO_FRAMES="$(mktemp -d)"
./infrastructure/check.sh
(cd backend && uv run python ../tests/e2e/demo.py)
```

The output is `../CivicAI-demo.mp4` relative to the repository root. Test Auth uses local signed tokens and an intercepted login endpoint. The graph uses fixture providers. The mock department receives real loopback HTTP. The silent walkthrough combines actual screens and result cards from separate test cases. Do not publish recordings of live cases.

## Audit update

Migrate through 006 and reapply infrastructure/grants.sql as the schema operator if using split roles. For the backend Dockerfile built from backend, mount the synthetic dataset directory read-only at /srv/datasets/official for the import job. For category search the embed command now indexes the 30 category labels first, then screened historical cases. A partial category index disables semantic category selection until complete. The batch limit is shared across both stages. Each new vector may consume quota. Set PROVIDER_RPM and PROVIDER_CONCURRENCY according to account limits. Run the worker and API with the same Redis database.

Automatic linking, routing and resolution remain opt-in. A matching history suggestion alone does not authorize assignment. A reviewer should choose Modify for an ambiguous duplicate and explicitly choose a shared or separate incident. For a quick evaluation without hosted providers, use the updated test guide and the standalone offline catalog diagnostic.

## Troubleshooting the interactive portal

- Use separate citizen, officer, reviewer and administrator accounts. Changing an account's role replaces its previous role. An officer sees only assigned cases. Check the officer ID, department, availability, clearance and capacity on the work queue. Use Administration → Officer roster to correct the department. The local eight-policy demo and official catalog use different department names.
- In Reviews, Approve accepts the unchanged proposal. Choose Modify after changing the officer, category, incident or priority. Provide a reason. The worker checks the route again before assignment. If the case returns to review, inspect the new reason. The reviewer clearance flag allows handling protected cases. Protected work also requires an eligible cleared officer.
- The administration panel counts background provider attempts. A Gemini timeout can coexist with a successful workflow. The default GEMINI_READ_TIMEOUT is 22 seconds. With a configured fallback a timeout proceeds directly to that provider. Restart the API and worker after configuration changes.
- Recording stays local until transcription or submission for review. Removing the clip excludes it from the report. After an upload, removing it cannot recall the transmitted audio or erase existing text. Check the text separately. Only use synthetic recordings. Turn on restricted handling before recording sensitive cases.
- Allow location in browser and OS settings. The map waits for an accuracy estimate of 100 m or better. Verify the pin even when a fix succeeds. Use manual coordinates or click the map if the device estimate is inaccurate.
