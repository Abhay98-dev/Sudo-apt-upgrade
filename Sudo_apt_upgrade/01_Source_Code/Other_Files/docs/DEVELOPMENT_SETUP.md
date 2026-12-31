> The [six-agent report](ENGINEERING_REPORT.md) and [official setup](DEMO_GUIDE.md) supersede overlapping legacy instructions and earlier test results below. See [agent contracts and policy](MULTI_AGENT_ARCHITECTURE.md).

# Local development

Use a dedicated synthetic Supabase project. Keep a separate project for each trusted organization. This build auto-enrolls any authenticated subject in the single configured organization as a citizen.

1. Create the two env files described in the README. Set DATABASE_URL to a direct PostgreSQL connection URI with TLS, URL-encoded credentials and a database that accepts connection options. Supply MIGRATION_DATABASE_URL if the schema owner differs. Use PostgreSQL session semantics. Test the provider's pooler separately before adopting it. The Alembic owner needs schema privileges and PostGIS and vector installed in public or extensions. For an empty project the first migration requests both in public.
2. Use the same HTTPS project URL without a trailing slash for SUPABASE_URL and VITE_SUPABASE_URL. Configure email/password authentication, an asymmetric JWT signing key and localhost confirmation redirects. Put the public client key only in VITE_SUPABASE_PUBLIC_KEY. Keep the default ORG_ID for the demo or choose a stable UUID before seeding.
3. For evidence uploads, use infrastructure/storage.sql in the development project's SQL editor. Verify the resulting bucket is private and existing storage policies deny anonymous and regular user access. Set STORAGE_SERVICE_CREDENTIAL to the server-only Supabase service role JWT. A missing bucket or credential leaves plain text submission available.
4. Run infrastructure/dev.sh from the root. It installs locked dependencies, starts Redis, upgrades Alembic, seeds rules, initializes checkpoint tables and runs the web app, API, worker, publisher and one scheduler. For initial setup the database account used by the checkpoint initializer needs permission to create tables. See DATABASE.md for a split-role setup.
5. Sign up four synthetic accounts and sign in once per account. Check the subject UUID in Supabase Auth. From backend, run the following commands with the actual UUIDs and operator database access.

```bash
uv run python -m app.manage REVIEWER_UUID reviewer --restricted
uv run python -m app.manage OFFICER_UUID officer
uv run python -m app.manage ADMIN_UUID admin
```

Keep the fourth account as citizen. In Administration, register the officer under **Public works** with positive capacity. Add a separate restricted officer with the operator's `--restricted` flag under **Restricted cell** for confidential cases. Refresh after a role change. Disable a membership with `uv run python -m app.manage UUID citizen --disable`.

## Manual demonstration

Submit a road defect with a confirmed map pin. Copy the tracking ID. In the reviewer's work queue choose ROADS, an eligible officer and priority, then assign. The officer starts work and resolves with a note. The citizen checks the timeline and notifications, then closes or requests reopening with an explanation. For linked reports use the same category, active officer and a nearby compatible report. The incident dropdown lists eligible IDs.

## Optional provider configuration

Review provider permissions, quotas and data handling first. Leave AI_ENABLED and AUTO_ROUTE false until ready. Set GEMINI_API_KEY, GEMINI_MODEL and a multilingual EMBEDDING_MODEL supporting 768 dimensions. To enable the text fallback explicitly set FALLBACK_ENABLED, FALLBACK_AI_BASE_URL including the API version, FALLBACK_AI_MODEL and FALLBACK_AI_API_KEY for an independent OpenAI-compatible chat service. The speech endpoint is a full Whisper-compatible transcription URL in SPEECH_URL plus SPEECH_MODEL and SPEECH_API_KEY. Speech requires consent before upload.

From backend, import history with `uv run python -m app.ai.retrieval ../datasets/history.jsonl`. Adding `--embed` makes external calls for history and rule sections. Set AI_ENABLED=true and restart processes. Review all proposals initially. Enable AUTO_ROUTE only after authorized evaluation. No automatic duplicate merge exists. Optional email requires implicit TLS SMTP settings, a sender and individual opt-in under Notifications.

When running manually use backend as the working directory. After `uv sync --frozen`, run `uv run alembic upgrade head`, `uv run python -m app.seed` and `uv run python -m app.ai.graph` once. See infrastructure/dev.sh for the individual runtime commands. Do not use --demo for real sign-ins. Its deterministic UUIDs are test-only.
