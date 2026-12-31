# Environment configuration

Use the templates in the prepared runtime root and `frontend/`. With just the submission folders these are `01_Source_Code/Other_Files/.env.example` and `01_Source_Code/Frontend/.env.example`. The backend reads `../.env` when launched from `backend/`. Exported variables override file values. Restart services after changing configuration. The automated test path uses separate fixtures.

## Required for interactive use

| Setting | Purpose and format |
| --- | --- |
| DATABASE_URL | PostgreSQL URI for the target database. Use session semantics, URL-encoded credentials and TLS for a remote connection. |
| MIGRATION_DATABASE_URL | Optional owner URI to that same database for Alembic. Empty uses DATABASE_URL. Run catalog operations with separate operator privileges. |
| REDIS_URL | Private Celery broker and coordination store. Local default `redis://127.0.0.1:6379/0`. |
| ORG_ID | Stable organization UUID shared by the API, CLI and workers. Decide before importing data. |
| ALLOWED_ORIGINS | JSON array of exact browser origins, e.g. `["http://localhost:5173"]`. |
| SUPABASE_URL | Auth project HTTPS URL without a trailing slash. Host the public signing keys for the project's asymmetric JWTs. |
| STORAGE_SERVICE_CREDENTIAL | Server-only Supabase service credential for private media. Omit for text-only use. |
| VITE_SUPABASE_URL, VITE_SUPABASE_PUBLIC_KEY | Frontend project URL and publishable key. The production Compose build also accepts the public key from the root environment. |
| VITE_API_URL | Browser-visible API origin, locally `http://localhost:8000`. All VITE values are public. |
| APP_ENV, APP_TIME_OFFSET_SECONDS | Default production clock with offset 0. Use `demo` only with synthetic data. A nonzero offset or simulated registers require demo mode. |
| GRIEVANCE_OFFICER_NAME, GRIEVANCE_OFFICER_CONTACT | Contact shown under My data & privacy. Leave contact empty until approved. |

Keep provider keys, service credentials and database URLs out of Git, Vite, screenshots and public traces. Never copy a teammate's .env into this package. The private server environment and the browser settings are separate.

## WhatsApp registration and two-way messaging

1. Configure an approved Twilio WhatsApp sender or join the test sandbox from a controlled number. Enable `WHATSAPP_ENABLED=true` with server-only `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN` and the assigned `TWILIO_WHATSAPP_FROM` in `whatsapp:+<international-number>` form.
2. Set a public HTTPS POST endpoint **ending in** `/webhooks/whatsapp/twilio` for incoming messages. Put the identical full URL in `WHATSAPP_WEBHOOK_URL`. A mismatched signature or account can cause 403. Missing configuration can cause 503. Keep signature verification enabled.
3. Start Redis, the API, publisher and a worker subscribed to `WHATSAPP_QUEUE` (default `notifications`). `WHATSAPP_SENDER_RPM` and `WHATSAPP_WEBHOOK_RPM` bound per-sender and overall request volume. `WHATSAPP_DRAFT_HOURS` sets draft lifetime. `WHATSAPP_ALLOW_AI` controls AI assistance on this channel alongside the global AI configuration.
4. `WHATSAPP_INTERACTIVE` enables buttons and lists where supported. Text choices remain usable if a template fails. For updates outside the 24-hour reply window provision an approved `TWILIO_UPDATE_CONTENT_SID`. Without it an out-of-window notification can be skipped. Photos require storage and voice requires speech configuration.
5. Send **english**, then **Irregular water supply in Nanded for 3 days**. Answer outstanding questions, choose C004 if asked, inspect the draft and send **YES**. Save the returned GRV reference. Send **status** followed by the reference, then **my reports**. Ask a question from the reviewer account and reply from the same chat. Check that the timeline and reply agree. For a restricted report verify the outgoing message withholds details.

The local harness verifies the workflow with simulated transport. Actual delivery requires the test above, an authorized number and a public endpoint. The local department simulator cannot deliver a WhatsApp message.

## AI, retrieval and authorization

| Settings | How to use them |
| --- | --- |
| AI_ENABLED, GEMINI_API_KEY, GEMINI_MODEL | Enable only after approving provider use. Supply a server key and available text model. |
| GEMINI_BACKUP_MODEL, GEMINI_READ_TIMEOUT, PROVIDER_TIMEOUT | Optional backup text model, Gemini read timeout and general provider timeout in seconds. A backup text model cannot supply a missing vector index. |
| EMBEDDING_MODEL | Exact model identifier for the 768-dimensional stored vectors. Check the active model before reusing indexes. |
| LOCAL_EMBEDDING_MODEL, LOCAL_EMBEDDING_PORT | Optional compatible Ollama model on loopback, port 11434. It needs its own complete index. |
| FALLBACK_ENABLED, FALLBACK_AI_API_KEY, FALLBACK_AI_MODEL, FALLBACK_AI_BASE_URL | Optional separate OpenAI-compatible text service and versioned base URL. Review data transfer first. |
| SPEECH_API_KEY, SPEECH_URL, SPEECH_MODEL | Transcription key, full Whisper-compatible endpoint and model. Use authorized synthetic recordings. |
| AI_REQUEST_RPM, PROVIDER_RPM, PROVIDER_CONCURRENCY | Application AI request limit, provider rate limit and parallelism cap. |
| CATEGORY_THRESHOLD, CATEGORY_MARGIN, MATCH_THRESHOLD | Category score, separation from the runner-up and history matching cutoffs. |
| AI_WEIGHT, HISTORY_WEIGHT, DECISION_THRESHOLD | Default decision score is 0.6 × model confidence + 0.4 × agreeing curated neighbours / 5. Default threshold is 0.8. Other policy and safety checks still apply. |
| SEARCH_RADIUS, DUPLICATE_THRESHOLD, CROWD_THRESHOLD | Nearby search in metres, duplicate score cutoff and crowd signal threshold. |
| AUTO_ROUTE, AUTO_LINK | Separate switches for eligible assignments and incident linking. Both default off. |
| AUTO_RESOLUTION, INFORMATION_CATEGORIES | Enable only for allowlisted informational categories (JSON array) with verified answers. Physical work needs a resolution workflow. |
| LEARN_FROM_CLOSURES | Allows eligible citizen-confirmed outcomes to become advisory examples. Reopening can withdraw them. |

From backend run `uv run python -m app.preflight --database`. Compare the active model, category vectors and eligible history vectors. The CSVs contain the source data. The teammate's existing embeddings stay local. For approved indexing only, `uv run python -m app.catalog embed --limit 10` can consume provider quota. Use `--local` for a separately configured local model. See `docs/JUDGING.md` for V1 reuse and the complete DEMO-42 fixture. Test manual review when retrieval is unavailable.

## Operations, delivery and observability

| Settings | Purpose |
| --- | --- |
| SCAN_SECONDS, PREVENTIVE_FRACTION | Beat scan interval in seconds and fraction of the SLA used for a preventive warning. |
| REMINDER_SECONDS, REMINDER_LIMIT | Optional backend overrides, default 86400 seconds and two reminders. Silence never confirms a resolution. |
| SLOW_REQUEST_MS, SLOW_QUERY_MS | Optional log thresholds for request and query latency. |
| SMTP_HOST, SMTP_PORT, SMTP_FROM, SMTP_USERNAME, SMTP_PASSWORD | Optional implicit TLS email, normally port 465. Use controlled opt-in inboxes. Blank host disables mail. |
| DISPATCH_URL, MOCK_TOKEN | Default loopback work-order endpoint. The local launcher shares a temporary bearer token. Separate processes need the same private random value of at least 24 characters. |
| DISPATCH_ALLOWED_HOSTS, DISPATCH_CA_FILE | JSON list of approved remote HTTPS hosts and optional private CA file. Keep empty for loopback. |
| SIMULATION_GATEWAY, DISPATCH_BY_CHANNEL | For a separate simulated receiver enable both, set APP_ENV=demo and DISPATCH_URL=http://127.0.0.1:8011/work-orders. |
| DEMO_STATUS_REGISTER | Demo-only JSON object of trusted DEMO- asset fixtures with category, taluka, question and answer. Default empty object. |
| LANGFUSE_ENABLED, LANGFUSE_PUBLIC_KEY, LANGFUSE_SECRET_KEY, LANGFUSE_BASE_URL | Optional trace export to the team's Langfuse project. Keep credentials server-side. |
| JUDGE_TRACE_URL | Approved public link to a sanitized synthetic trace. A local trace test cannot establish evaluator access. |
| SITE_DOMAIN, RELEASE, REDIS_PASSWORD | Production Compose domain, release identifier and private Redis password. See runtime docs/PRODUCTION.md before deployment. |

For a hosted rehearsal, run one synthetic case, inspect the filtered trace, share only an approved trace and set JUDGE_TRACE_URL. Open the link signed out. From backend run `uv run python -m app.preflight --verify-trace` and `uv run python -m app.preflight --judge`. Resolve any reported blockers including V1 vector coverage and the verified answer path. Verify separate work-order receipt, inbox, test WhatsApp and opted-in email delivery. No hosted access, public trace or production readiness is asserted by the package.
