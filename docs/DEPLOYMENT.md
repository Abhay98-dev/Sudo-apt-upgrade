> The [post-implementation audit](POST_IMPLEMENTATION_AUDIT.md) and [current matrix](PS_COMPLIANCE_MATRIX.md) supersede earlier results below.

# Deployment handoff

Development only. No VM, public DNS, Vercel project, production data or cloud deployment was provisioned.

1. Confirm ARM64 availability, service eligibility, limits, backups and incident ownership. Build backend/Dockerfile from backend for linux/arm64. Test Python 3.13 wheels, run dependency and container scans, and pin validated digests.
2. Build the portal from frontend with npm ci and npm run build. Configure only the public project URL, public key and HTTPS API origin. Serve dist with history fallback. Set CSP, frame and referrer restrictions at the hosting edge.
3. On a future private Oracle network run Caddy, API, worker, publisher, exactly one Beat and persistent authenticated Redis with AOF and noeviction. Use one application image with the commands from infrastructure/dev.sh and a writable Beat schedule under /tmp. Restrict inbound access to HTTPS, certificate validation and administrator-only SSH. Development Compose is unsuitable for public exposure.
4. Isolate credentials per process. Require TLS to Supabase, verify connection options, apply reviewed database and storage grants, migrate once and confirm checkpoint access. Test private upload and denied reads from a different user.
5. Monitor queue age, worker failures, SMTP outcomes, provider cooldowns, deadline scans, API latency, database pool pressure, disk and Redis persistence. Measure hosted limits separately. The single VM is a failure domain.
6. Test restoration of database and objects to a separate environment. For rollback stop publishers and workers, restore compatible image digests, verify schema compatibility and drain pending events. Prefer forward fixes. Do not drop tables to roll back a live release.

A production Compose stack, remote monitoring and release tag remain gated on the local and hosted validation records in TESTING.md.

## Run the official development configuration

Work from the repository root. Keep the existing environment files. The launcher applies migrations to the configured database. Verify that this is the intended synthetic project and take a restorable backup first. The following commands require Python 3.13 or 3.14, Node 22.12+, npm and Docker Compose. If uv is absent, install the audit version in a user-owned environment.

```bash
cd /home/lucifer/Documents/HackFusion/civic-ai
if ! command -v uv >/dev/null; then
  python3 -m venv "$HOME/.local/share/civicai-tools"
  "$HOME/.local/share/civicai-tools/bin/python" -m pip install uv==0.14.0
  export PATH="$HOME/.local/share/civicai-tools/bin:$PATH"
fi
(cd backend && uv sync --frozen && uv run python -m app.preflight)
```

For a temporary quota-free manual demo, run the next block in the same shell. These exports affect that shell only. The standard development configuration already enables AI in the original workspace. To use it later, start a fresh shell with uv on PATH. A fresh checkout must supply the settings in [development setup](DEVELOPMENT_SETUP.md).

```bash
export AI_ENABLED=false AUTO_ROUTE=false AUTO_LINK=false AUTO_RESOLUTION=false
export FALLBACK_ENABLED=false SPEECH_API_KEY='' SMTP_HOST='' LANGFUSE_ENABLED=false
docker compose -f docker-compose.dev.yml up -d --wait redis
cd backend
uv run alembic upgrade head
uv run python -m app.catalog validate
# Fresh V1 installation only. Skip if a later version is active.
uv run python -m app.catalog import
uv run python -m app.ai.graph
uv run python -m app.preflight --database
cd ..
./infrastructure/dev.sh
```

Confirm version and head both read `014`. The order after linked tasks `010` is WhatsApp `011`, privacy and consent `012`, field verification `013` and decision audit `014`. See [the teammate rehearsal guide](JUDGING.md) for V1 setup and the experimental schema. See [migration coordination and demo steps](EXTENSIONS_04_06.md) before upgrading. Expect 30 categories for V1, 40 for V2, 50 for V3 or 60 for V4. See the [Member A guide](MEMBER_A.md) for live activation, container mounts and migration 008 coordination. Preflight reports configuration presence, not successful authentication. The combined launcher installs frontend packages, repeats idempotent migration and initialization, and starts all local services. Check http://localhost:5173 and run ./infrastructure/smoke.sh in a second shell with uv on PATH. Use [the role walkthrough](DEMO_GUIDE.md) to sign in as synthetic citizens, reviewer, officer and administrator. The operator grants these roles only after first login. Review staff clearance separately. For fully isolated replay without Supabase use [Testing](TESTING.md).

### Database operator checklist

1. Keep Supabase development and production separate. Set DATABASE_URL to a direct or session-compatible PostgreSQL URL. Use MIGRATION_DATABASE_URL for Alembic when the owner differs. The catalog, seed, checkpoint setup and role CLI use DATABASE_URL, so run owner-only tasks with an operator connection in a separate shell. Do not leave owner credentials in the runtime environment. Use migrations and checkpoint setup before granting the runtime role.
2. For a split role, create a dedicated login named civic_app and apply infrastructure/grants.sql as owner. The script assumes that login. Run the service using that login, separately from operator tasks. The combined dev launcher is for development only. In production use separate service commands from DEMO_GUIDE.md and mount the dataset read-only in the import job.
3. Migration 004 adds category vectors, reusable draft vectors, verified input version, a unique dispatch key and query indexes. Migration 005 enforces new receipt references immediately and leaves legacy rows for explicit validation. Inspect the orphan count in preflight. If zero, execute the following as schema owner and repeat preflight. If nonzero, reconcile with the event ledger before validation. Never delete legacy receipts merely to pass validation.

```sql
ALTER TABLE civic.mock_receipts VALIDATE CONSTRAINT receipt_event;
```

4. Test backup restoration. Migration 002 refuses destructive downgrade. Later migration downgrades can lose derived vectors or enforcement. Restore the reviewed database and storage snapshot if a release rollback requires them.

## Staged live verification

Use a dedicated synthetic project. Keep external services disabled until the corresponding step is approved. Each live provider step can consume quota. Commands below run from backend, with Redis available. Do not run database-reset tests in this shell.

1. **Supabase.** Set matching SUPABASE_URL and frontend VITE_SUPABASE_URL, a public VITE_SUPABASE_PUBLIC_KEY, and the backend-only STORAGE_SERVICE_CREDENTIAL. Review infrastructure/storage.sql before applying it to a private development bucket. Configure email/password sign-in, asymmetric JWTs and the actual frontend callback origin. Sign in with two synthetic accounts. Upload a synthetic photo. The owner should see it and the second account should get 404 for the same report and attachment. Verify an unassigned officer cannot open the case. Check readiness with curl -fsS http://localhost:8000/health/ready.
2. **Primary and embeddings.** Supply GEMINI_API_KEY, GEMINI_MODEL, optional GEMINI_BACKUP_MODEL, EMBEDDING_MODEL, PROVIDER_RPM and PROVIDER_CONCURRENCY. Check account limits and 768-dimension compatibility. First run the small live test below with fallback off. It invokes three synthetic text analyses and one embedding, with retries possible. It checks API compatibility only. Inspect preflight counts before indexing. The optional batch first indexes missing category labels and then eligible historical cases. Stop when counts match. Never rebuild solely to repeat the audit.

```bash
FALLBACK_ENABLED=false LIVE_AI=1 uv run pytest -q tests/test_live.py
uv run python -m app.preflight --database
# Optional, after approval and only if this model space is incomplete
uv run python -m app.catalog embed --limit 10
```

3. **Fallback.** Set FALLBACK_AI_BASE_URL to an approved HTTPS OpenAI-compatible base, plus FALLBACK_AI_API_KEY and FALLBACK_AI_MODEL. Verify a single synthetic request below. It temporarily omits the primary key. Re-enable primary afterward. Embeddings have no secondary provider.

```bash
GEMINI_API_KEY='' FALLBACK_ENABLED=true uv run python -c 'from app.ai.providers import analyze; u=[]; r=analyze("Irregular water supply in Nanded",["C004"],u); assert u and u[-1]["provider"]=="fallback" and r.category=="C004"; print("Fallback classification passed")'
```

4. **Speech.** Configure SPEECH_API_KEY, SPEECH_MODEL and the full HTTPS transcription endpoint in SPEECH_URL. Restart the API and workers. Use synthetic Marathi audio with explicit consent. Check transcript editing and confirmation, then repeat without consent and verify no external speech job. For protected information use manual entry. No translation service is deployed.
5. **Dispatch and email.** Keep MOCK_TOKEN backend-only. Independent processes need the same token generated with python -c 'import secrets; print(secrets.token_urlsafe(32))' and stored privately. Use a shared loopback namespace, or, when the API and workers run on separate hosts, set DISPATCH_URL on the workers to the API's private https address ending in /mock-api/work-orders and list its host name in DISPATCH_ALLOWED_HOSTS, for example ["api.internal.example"]. Plain http is accepted only for 127.0.0.1, localhost and ::1. The backend refuses to start with any other DISPATCH_URL, because MOCK_TOKEN is sent to that address. If that https address uses a certificate from a private authority, set DISPATCH_CA_FILE to the authority's PEM file. Delivery then trusts only that authority. Leave it empty for a publicly trusted certificate. SSL_CERT_FILE is ignored for delivery. Verify one received work order and one preventive escalation in Administration with the isolated workorder test. Simulated previews require no mail or WhatsApp account. Enable SMTP_HOST, SMTP_PORT, SMTP_FROM, SMTP_USERNAME and SMTP_PASSWORD only in a test tenant with exclusively controlled opt-in addresses. WhatsApp uses the optional Twilio transport in step 8 and stays off until WHATSAPP_ENABLED=true.
6. **Langfuse.** Configure LANGFUSE_ENABLED=true, LANGFUSE_BASE_URL, LANGFUSE_PUBLIC_KEY and LANGFUSE_SECRET_KEY. Restart API and worker. With AI_ENABLED=true submit a new synthetic C004 draft, confirm and trigger review. Find its correlation UUID in reviewer audit history, remove UUID hyphens when searching by trace ID, and verify intake, memory, candidates, policy, forecast when staffed, action, notification and review decision. Follow [the trace-release check](OBSERVABILITY.md). Share only a designated sanitized example. Verify access signed out. Put that reviewed same-host HTTPS URL in JUDGE_TRACE_URL with no query, credentials or fragment, restart the API, verify the admin link and include the URL separately in the judge submission. No local setting publishes a trace.
7. **Host.** Provision a private VM and database, TLS and a trusted reverse proxy. Block public access to Redis, PostgreSQL, the internal mock receiver and management interfaces. Set ALLOWED_ORIGINS to the exact frontend origins as a JSON list. Set frontend VITE_API_URL to the public HTTPS API origin without /api/v1, rebuild, then run the role walkthrough on the deployed domain. Keep AUTO_ROUTE, AUTO_LINK and AUTO_RESOLUTION false until separate risk approval and independent validation. Test process restart, replay, upload denial and a restored backup before any pilot.
8. **WhatsApp (Twilio).** Optional. Apply migration 011 (`uv run alembic upgrade head`) and reapply infrastructure/grants.sql. Set WHATSAPP_ENABLED=true, TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN and TWILIO_WHATSAPP_FROM in the private environment file; never commit them. Expose the API over HTTPS and set the Twilio "When a message comes in" webhook to `https://<public-host>/webhooks/whatsapp/twilio` with POST. Set WHATSAPP_WEBHOOK_URL to that exact address so signatures are checked against a fixed URL and not against forwarded headers. The webhook only verifies, rate-limits and queues, so the Celery worker must consume the queue named by WHATSAPP_QUEUE (default `notifications`) and the outbox publisher must run for status updates. Free-form replies work only within 24 hours of the citizen's last message; outside that window set TWILIO_UPDATE_CONTENT_SID to an approved template or the update is skipped and logged as `whatsapp_window_closed`. Photos need STORAGE_SERVICE_CREDENTIAL and voice notes need the speech settings from step 4. Test with a synthetic number only: report, confirm with YES, ask for status by tracking id, then check that a restricted case sends only the private-update line. Responses: 503 means the integration is disabled or a Twilio setting is missing, and 403 means the signature or account did not match, usually a webhook URL mismatch.
9. **WhatsApp buttons and lists.** On by default with WHATSAPP_INTERACTIVE=true; set it to false for text-only replies. The service shows the review card, the Yes / No and Fixed / Not fixed choices, the language choice, and the category, area and option lists as tappable messages. They are session messages built from Twilio Content templates, so they need no WhatsApp approval, and the service creates the templates it needs in the Twilio account on first use. To create all 31 ahead of a demonstration, run `uv run python -m app.modules.whatsapp_ui sync` from backend with the Twilio settings loaded; it prints one line per template and exits non-zero if any could not be made. Twilio does not offer templates on a Trial account: it answers HTTP 401 with "This feature is not available on a Trial account". The command then prints that reason, and the service sends plain text with numbered choices and asks Twilio again only after one hour. To get the tappable messages, upgrade the Twilio account and run the command again. A changed wording gets a new template name, so older templates named `civicai_*` can be deleted in the Twilio console after a release. Every tappable message has a plain-text twin: a send Twilio refuses is replaced by text at once, and one Twilio accepts but later reports as failed or undelivered is resent as text, after which that number gets text only for 24 hours. For those delivery reports the service gives Twilio the webhook address as the status callback, so each tappable message adds about four webhook requests that count against WHATSAPP_WEBHOOK_RPM, and tappable messages are sent only when that address is HTTPS. Typed replies always keep working: every button and list row can be answered by typing its label. Redis holds, per tappable message, the recipient and the fallback text for at most 10 minutes (`wa:ui:<message id>`), the labels last shown to a number for 24 hours (`wa:ui:last:*`, no report text) and, only when WHATSAPP_WEBHOOK_URL is empty, the last signed webhook address (`wa:ui:hook`). A protected report is never placed in a template: its card carries only the question.

## Upgrade for continuous case memory

Apply 006 before starting the updated application. Stop older workers and publishers before accepting learning events. From backend run `uv run alembic upgrade head` with the schema owner, then reapply infrastructure/grants.sql for split roles. Use `uv run python -m app.preflight --database` to confirm the current head and inspect learned_vectors separately from history_vectors. Restart the API, workers and publisher together. No catalog reimport or bulk embedding is needed. AI_ENABLED and LEARN_FROM_CLOSURES must both be true to learn. The latter defaults to true. Each new eligible summary can incur embedding charges. Use synthetic cases for the [demonstration and withdrawal test](AI_WORKFLOW.md#demonstration).
