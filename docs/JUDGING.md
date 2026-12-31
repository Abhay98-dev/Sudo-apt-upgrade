# CivicAI rehearsal on the teammate's machine

Start from the checkout that includes migration `014`. Keep the teammate's embeddings on that machine. Use synthetic reports and a dedicated demo organization. The original V1 data is a reproducible rehearsal set. Judges may submit unseen cases. Preserve support for the later policy versions.

## 1. Identify the database first

From the repository root, check the server `.env` and `frontend/.env`. Never commit either. The API, Celery and CLI must use the same organization and database. Set `EMBEDDING_MODEL` to the exact model that built the stored vectors. Keep `MIGRATION_DATABASE_URL` empty unless it is the owner connection to that same target.

```bash
cd backend
uv sync --frozen
source .venv/bin/activate
alembic heads
python -m app.preflight --database
```

The expected single head is `014`. If the database is already on this migration line, back it up and test the upgrade on a copy. The expected order is linked tasks `010`, WhatsApp `011`, privacy and consent `012`, field verification `013` and decision audit `014`. Early copies of the field verification branch used `011` and `012` for its own tables. Alembic stops with a clear message on such a database. Recreate a disposable one, or reconcile a copy before upgrading. Run `alembic upgrade head` only on the intended compatible database. For a separate runtime role, reapply `infrastructure/grants.sql` as owner after migrations and checkpoint setup. Run the application with the runtime account.

**If the database reports `workflows`, do not stamp it or start the dev launcher against it.** That experimental schema has different task and evidence tables. A production conversion of legacy records needs a separate mapping and reviewed migration. Use a separate local rehearsal database as described below. Take the same route for active V2 when rehearsing the official V1 data. Existing V2 data stays available in its own database.

## 2. Choose the V1 environment

If the correct V1 catalog and vectors are already installed on a compatible database, skip this section. Never reset an active V2 catalog to V1.

For an isolated rehearsal, use PostgreSQL 15+ with pgvector and PostGIS available. The following commands assume the teammate's local PostgreSQL tools are configured for the intended local cluster. Keep the same `ORG_ID` as the V1 source. The URL prompt reads the source privately into the shell.

```bash
createdb -h 127.0.0.1 civicai_demo
read -rs -p 'Existing local database URL with V1 vectors: ' CIVIC_SOURCE_DATABASE_URL
echo
export CIVIC_SOURCE_DATABASE_URL
read -rs -p 'New local civicai_demo database URL: ' DATABASE_URL
echo
export DATABASE_URL APP_ENV=demo MIGRATION_DATABASE_URL=''
alembic upgrade head
python -m app.prepare_v1 --reuse-local-vectors
unset CIVIC_SOURCE_DATABASE_URL
python -m app.ai.graph
python -m app.preflight --database
```

Use explicit localhost URLs without query parameters. Both databases stay on the teammate's machine. The optional reuse command reads the source in a read-only transaction. It copies only compatible 768-dimensional vectors for matching official category data or identical eligible synthetic descriptions, with the same organization, model and V1 revision. Repeating it leaves existing vectors in place. It never transfers live cases, accounts, credentials, learned examples or role grants. For a blank demo with no source, use `python -m app.prepare_v1` instead. Keep the target settings in the same shell or set the local server `.env` accordingly before launching. Restore the original configuration after rehearsal.

Confirm V1 has 30 categories, 20 departments and 800 references. Check `category_vectors` against `categories` and `history_vectors` against `eligible_history`. Excluded histories never become searchable through this script. Investigate any gaps. If approved to spend Gemini quota, `python -m app.catalog embed --limit 10` fills up to ten missing vectors in the active snapshot per run. It never repairs missing historical links.

### Optional offline embedding fallback

`GEMINI_BACKUP_MODEL` is for text generation. It cannot replace an embedding model. On an outage, the worker can reuse an exact active, same-model synthetic input. Other queries require a separate compatible local index or go to review. To enable the independent fallback, run an Ollama server on loopback with an installed, pinned, 768-dimensional embedding model. Set `LOCAL_EMBEDDING_MODEL` to its exact installed name and `LOCAL_EMBEDDING_PORT=11434` in the server environment. Check the endpoint returns a nonzero 768-element vector for the model before rehearsing.

```bash
python -m app.catalog embed --local --limit 100
python -m app.preflight --database
```

Repeat the local command until all eligible historical vectors and category labels are indexed. These are separate vectors under an `ollama:` model identifier. Gemini vectors are preserved. Never reuse a model tag after changing its weights. Confirm similarity and agreement thresholds using fresh reports. A low score, missing evidence, missing clearance or an unresolved duplicate still requires a human.

## 3. Start the synthetic rehearsal

Use these values in the server environment for this demo only. Keep any real email account disabled. Do not send to contact details from the CSVs.

```dotenv
APP_ENV=demo
AI_ENABLED=true
AUTO_ROUTE=true
AUTO_RESOLUTION=true
INFORMATION_CATEGORIES=["C013"]
DEMO_STATUS_REGISTER={"DEMO-42":{"category":"C013","taluka":"Nanded","question":"Revenue and Land Records / Delayed certificate / record service","answer":"Sample certificate 42 is ready for collection at the demonstration desk."}}
SIMULATION_GATEWAY=true
DISPATCH_BY_CHANNEL=true
DISPATCH_URL=http://127.0.0.1:8011/work-orders
SMTP_HOST=
```

From the repository root run `./infrastructure/dev.sh`. It starts a separate local HTTP receiver on port 8011 with the same temporary bearer secret as the worker. The launcher also applies migrations, so check both database URLs first. Use a dedicated Redis instance for the rehearsal. If running separate processes, set a random server-only `MOCK_TOKEN` of at least 24 characters in both processes and run `uvicorn app.demo_gateway:app --host 127.0.0.1 --port 8011 --no-access-log` from `backend`.

Sign in once using each synthetic Supabase account in a fresh environment. Assign trusted roles with `python -m app.manage <auth-uuid> officer`, `reviewer` or `admin` from the backend operator shell. In the admin roster, ensure available duty officers with capacity for Water Supply Department and Revenue Department. Use separate accounts with the appropriate scope for review. A new database has no inherited roles.

### Demonstrate three outcomes

1. Submit **Water Supply / Irregular water supply**, Nanded, with a confirmed pin away from existing incidents. Confirm the draft. Expect an automatic assignment when the policy, historical agreement and available officer checks pass.
2. Submit **Revenue and Land Records / Delayed certificate / record service**, Nanded, asset **DEMO-42**, without a pin or attachments. Confirm the draft. The exact server-side demonstration record can propose a resolution only after passing all normal automatic assignment checks. The timeline identifies the synthetic source. The citizen can confirm or dispute it. A changed question or asset cannot use this lookup. Outside demo mode the only answer source is an authorized, case- and version-bound database record.
3. Try an ambiguous report and a protected report. Verify review or clarification, identity protection, absence of external dispatch for protected cases and no automatic closure. Reviewers can inspect the actual policy version, scores, threshold and references. Do not lower thresholds to force a demonstration.

Run `python -m app.preflight --judge` from the backend. It reports configuration and coverage blockers, including the public trace. Counts for automated assignments and proposals exclude reviewer decisions. These are historical counters. Always check the new case itself.

## 4. Inspect delivered messages and departmental webhooks

Each channel is a separate outbox event with its own idempotency key. The local receiver stores sanitized work orders under the department's channel and simulated messages under pseudonymous mailboxes. An inbox receipt appears after acknowledgement. To inspect aggregate deliveries locally run the following command.

```bash
python -c 'import sqlite3,pathlib; p=pathlib.Path.home()/".local/state/civicai-demo/deliveries.sqlite3"; print(sqlite3.connect(p.as_uri()+"?mode=ro",uri=True).execute("select channel,count(*) from deliveries group by channel").fetchall())'
```

The simulation makes real HTTP requests to a local test service. It sends no messages to real phones or mailboxes. For optional live email, use an authorized TLS SMTP host, port, sender and credentials, plus explicit user opt-in. Use only approved test recipients. The gateway never sends WhatsApp messages. Real ones go through Twilio only when `WHATSAPP_ENABLED=true`, so keep it `false` for a fully offline rehearsal.

For a team-owned external workflow set `SIMULATION_GATEWAY=false`, `DISPATCH_URL` to its HTTPS endpoint, `DISPATCH_ALLOWED_HOSTS` to a JSON array containing its exact hostname and `MOCK_TOKEN` to a shared server secret. Set `DISPATCH_BY_CHANNEL=true` for a route ending in the channel ID. A single n8n webhook can instead use `false` and switch on the JSON channel field. Verify the bearer token and department mapping, persist the idempotency key, then respond with HTTP 200 and `{"id":"<Idempotency-Key header>","accepted":true}`. Replays must return the original receipt. Reject a changed payload for the same key. Never resolve the mock IDs as real contact endpoints.

## 5. Publish a reviewed Langfuse trace

Set `LANGFUSE_ENABLED=true`, the HTTPS `LANGFUSE_BASE_URL`, `LANGFUSE_PUBLIC_KEY` and `LANGFUSE_SECRET_KEY` on the server only. Restart the API and workers. Submit a synthetic case. In the reviewer audit copy the correlation ID and search Langfuse for the UUID without hyphens. Inspect the full trace, including retrieval references, handoffs, decision score and threshold, policy, webhook and notification. Inspect metadata for privacy before sharing. Share only a reviewed synthetic trace or dashboard with the access the judges require.

Put the reviewed same-host HTTPS share URL in `JUDGE_TRACE_URL` without credentials, query or fragment. Restart the services and run `python -m app.preflight --judge --verify-trace`. This checks SDK authentication and an anonymous HTML response without following redirects. **Open the URL signed out** to verify it actually shows the expected trace and no private data. Confirm the link in Admin → System and include it with the submission. A successful HTTP response alone cannot establish public visibility.

## 6. Verify the audit contract

The reviewer case view and the read-only `civic.decision_audit` view return the required fields. The underlying `audit_logs.actor` remains a UUID for human attribution. The event records preserve the actual provider, local classifier or embedding model that supplied the evidence. The policy engine has its own field. Confidence can be a classification score or the combined decision score. Deterministic system actions have no fabricated probability. Legacy records with missing provenance stay incomplete.

```sql
SELECT actor, model, confidence, timestamp, reasoning, event
FROM civic.decision_audit
WHERE org = current_setting('civic.demo_org')::uuid AND actor = 'AI_SYSTEM'
ORDER BY id DESC LIMIT 10;
```

Set the session value first with `SET civic.demo_org = '<your organization UUID>'` as an authorized operator. For regression tests use `./infrastructure/check.sh` only with the disposable test database. It runs no live AI calls.
