# Install and verify CivicAI

Use a disposable environment for evaluation. Start with the [requirements](Requirements.txt) and [configuration reference](Environment_Configuration.md). All shell blocks use Bash. Run commands from the runtime root unless a block changes directories.

## 1. Choose the working directory

**Full Git checkout.** Use the root containing `infrastructure/dev.sh`. The submission folder contains a portable copy. Verify it with `python3 Sudo_apt_upgrade/01_Source_Code/prepare.py --check .`.

**Only the six submission folders.** From the directory containing `01_Source_Code`, choose a fresh destination.

```bash
python3 01_Source_Code/prepare.py ../civicai-demo
cd ../civicai-demo
```

The standard-library script checks the SHA-256 manifest, restores lowercase paths, puts migrations in `backend/migrations` and SQL scripts in `infrastructure`, and restores executable scripts. It refuses to overwrite a directory. The submission README remains in `02_Documentation`. On Windows use a Linux filesystem under WSL with LF line endings.

## 2. Reproduce the automated demonstration without provider keys

Use a fresh copy with **no .env files**, dedicated ports and no existing services on those ports. The test database is disposable. The tests reset their own test data and use Redis DB 14. Never point them at a shared service.

```bash
export COMPOSE_PROJECT_NAME=civicreplay
./infrastructure/check.sh
docker compose -f docker-compose.dev.yml --profile test stop
unset COMPOSE_PROJECT_NAME
```

The script starts Redis and a PostgreSQL test container, runs npm ci, ESLint, TypeScript and Vite, installs frozen Python dependencies, runs Ruff and Alembic, then executes pytest and browser scenarios. The live provider test is opt-in. For optional screenshots set `DEMO_FRAMES` to an existing, empty absolute directory before running. The browser uses synthetic identities, provider fixtures and test storage. The harness exits after the scenarios.

## 3. Configure an interactive installation

1. Create a dedicated synthetic Supabase project. Enable email/password sign-in with verification, asymmetric JWT signing and redirects for `http://localhost:5173`. Use the matching project URL and public key in the frontend. Keep private keys server-side.
2. Provide a dedicated PostgreSQL database with PostGIS and pgvector available. The migration owner must be able to create the schema and extensions. Use a direct connection with session semantics. For Supabase Storage, apply `infrastructure/storage.sql` in the matching project's SQL editor. Confirm private access and set the backend storage credential before testing photos.
3. Copy the templates once. Fill in the database URL, origin, organization, auth and client settings using [Environment_Configuration.md](Environment_Configuration.md). Leave optional services off for a manual demo.

```bash
test -f .env || cp .env.example .env
test -f frontend/.env || cp frontend/.env.example frontend/.env
# Edit the files locally before the next commands.
(cd backend && uv sync --frozen && uv run python -m app.preflight && uv run alembic heads)
```

## 4. Initialize only a fresh, dedicated database

Back up existing installations and inspect `uv run python -m app.preflight --database` from backend first. The expected single head is `014`. Stop for a legacy `workflows` marker or experimental field tables at 011 or 012. Never stamp over a mismatch. See `docs/JUDGING.md` in the runtime for recovery and optional read-only reuse of compatible local vectors. Skip V1 import if the catalog is already present. Keep later policies in their own installation.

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

Check for V1, 30 categories, 20 departments and 800 historical rows. The import leaves embedding generation separate. Only screened records are eligible for retrieval. For separate operator and runtime logins, initialize as owner, apply `infrastructure/grants.sql` for the provisioned civic_app role after checkpoint setup and run the app with the restricted login. The catalog CLI uses DATABASE_URL. Never give the web client owner credentials.

## 5. Start the portal and assign roles

```bash
./infrastructure/dev.sh
```

The launcher also runs migrations, policy initialization and checkpoint setup. Confirm the target first. It runs Vite, Uvicorn, a Celery worker with two processes, Beat and the outbox publisher. In another shell run `./infrastructure/smoke.sh`. Open [the portal](http://localhost:5173) and [API documentation](http://localhost:8000/docs). A healthy HTTP response alone does not verify asynchronous work.

Register and sign in once with four distinct controlled accounts. The default role is citizen. Obtain each staff member's Auth UUID and substitute it below. Run with operator access from the runtime root.

```bash
(
  cd backend
  uv run python -m app.manage REVIEWER_UUID reviewer
  uv run python -m app.manage OFFICER_UUID officer
  uv run python -m app.manage ADMIN_UUID admin
)
```

Refresh the sessions. Grant `--restricted` only to separately authorized staff. In Administration add the officer to Public Works Department for V1 C001, select duty tier, mark available and set positive capacity. Provide supervisor and senior profiles for escalation and staff each additional department in the scenario. The directory's assignee labels do not create logins.

File a pothole, confirm the summary and save the tracking ID. In manual mode assign it from review. Start work as the assigned officer, submit repair evidence where needed, record the review decision, resolve, then verify the citizen inbox. Close with feedback or dispute it. See the [test cases](../04_Test_Cases/Test_Cases.pdf) for alternate paths.

## 6. Rehearse live features and stop safely

Follow the [WhatsApp and AI checks](Environment_Configuration.md) before enabling external sends. After configuration changes restart the API, workers, publisher and scheduler together. Use one Beat process. Ctrl+C stops the launcher. Stop its Redis service with `docker compose -f docker-compose.dev.yml stop redis` after work drains.

| Symptom | First check |
| --- | --- |
| No assignment | Check active policy, officer department and capacity, clearance, review reason and whether AUTO_ROUTE is enabled. |
| Case stays in triage | Check the publisher, Redis URL and worker queues. Compare the event ID with attempts and AI runs. Avoid resubmitting the report. |
| Sign-in fails | Match the Auth URL, JWT signing setup, frontend key and allowed origin. |
| Missing media | Verify private bucket access and the server credential. Test typed submission separately. |
| Missing trace or history | Check model identity, eligible vector coverage and the hosted trace checks. Keep manual review available. |
