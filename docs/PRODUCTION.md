# Production runbook

How to run the whole stack on one Linux VM with `docker-compose.prod.yml`. The database stays on hosted Supabase. Read `docs/DEPLOYMENT.md` first: its release gates and security rules still apply.

## What runs

| Service | Job |
| --- | --- |
| `web` | Caddy. Gets HTTPS certificates, serves the built portal, and passes `/api/*`, `/webhooks/*` and `/health*` to the API. The only service with host ports (80 and 443). |
| `api` | FastAPI under uvicorn with 2 processes. |
| `worker` | Celery worker for the `ai`, `maintenance` and `notifications` queues. |
| `beat` | Celery beat. Exactly one. |
| `publisher` | Outbox publisher. Exactly one. |
| `redis` | Queue and rate-limit store, kept in the `redis_data` volume. No host port. Needs the password in `REDIS_PASSWORD`. |

The Compose project is named `civic-prod`. Each container keeps at most 5 log files of 10 MB. Requests to `/mock-api/*` from outside get 404.

## Prerequisites

- A Linux VM with Docker Engine and the Compose v2 plugin.
- A DNS record for the domain that points at the VM, with TCP ports 80 and 443 open. Caddy needs both to get a certificate.
- A Supabase project with the `civic_app` login created (see `docs/DEPLOYMENT.md`).
- This repository on the VM with a root `.env` file. Start from `.env.example`.

## Values to set in `.env`

- `SITE_DOMAIN`: the public host name without `https://`. If it is missing, the stack serves `localhost` with a certificate that browsers warn about.
- `RELEASE`: the image tag for this release, for example a date. Keep it in `.env` so every command uses the same images.
- `REDIS_PASSWORD`: the password for the stack's own Redis. Compose stops with an error if it is missing. Use letters and digits only, because it goes into a URL. Create it once with `python -c 'import secrets; print(secrets.token_hex(24))'`.
- `DATABASE_URL`: the runtime login through the Supabase session pooler on port 5432. Do not use the transaction pooler, because the backend sets session options on each connection.
- `SUPABASE_URL`, `STORAGE_SERVICE_CREDENTIAL`, `ORG_ID`.
- `ALLOWED_ORIGINS`: `["https://<domain>"]`.
- `MOCK_TOKEN`: a fixed random value of at least 24 characters. Create it once with `python -c 'import secrets; print(secrets.token_urlsafe(32))'` and keep the same value across releases.
- `DISPATCH_URL`: leave at `http://127.0.0.1:8000/mock-api/work-orders`. The worker shares the API's network, so this address reaches the API.
- `APP_ENV=production`. Keep `AUTO_ROUTE`, `AUTO_LINK` and `AUTO_RESOLUTION` false.
- `VITE_SUPABASE_PUBLIC_KEY`: the public Supabase key for the portal. The portal build stops without it.
- Optional: `VITE_SUPABASE_URL` (default: `SUPABASE_URL`) and `VITE_API_URL` (default: `https://<SITE_DOMAIN>`).
- The AI, speech, mail, WhatsApp and Langfuse names in `.env.example`, as needed.

`REDIS_URL` in `.env` is ignored, because Compose points every service at the stack's own Redis with `REDIS_PASSWORD`. Compose expands `$` in `.env`, so put any value that contains `$` in single quotes. Do not keep `MIGRATION_DATABASE_URL` or any owner login in `.env`.

## First deploy

Run every command from the repository root. `$OWNER_URL` is the database owner's connection string, held only in your shell. The `run` commands also start `redis`.

1. Build the images:
   `docker compose -f docker-compose.prod.yml build`
2. Apply the migrations as owner:
   `docker compose -f docker-compose.prod.yml run --rm -e MIGRATION_DATABASE_URL="$OWNER_URL" api alembic upgrade head`
3. Create the AI checkpoint tables as owner:
   `docker compose -f docker-compose.prod.yml run --rm -e DATABASE_URL="$OWNER_URL" api python -m app.ai.graph`
4. A new database also needs the catalog import described in `docs/DEPLOYMENT.md`. The dataset is not inside the image.
5. Reapply `infrastructure/grants.sql` as schema owner, in the Supabase SQL editor or with `psql`. The file is not inside the image.
6. Check the result:
   `docker compose -f docker-compose.prod.yml run --rm api python -m app.preflight --database`
   `database.current` and `configuration_only.mock_token` must both be `true`. The `frontend_env_file` section reads false inside the container. Ignore it.
7. Start the stack:
   `docker compose -f docker-compose.prod.yml up -d`
8. Open `https://<domain>/health/ready`, then sign in to the portal. Supabase Auth must accept `https://<domain>` (see `docs/DEPLOYMENT.md`).

## Update

1. Make sure you have a Supabase backup that you can restore.
2. Put the new code on the VM and set a new `RELEASE` in `.env`.
3. Build: `docker compose -f docker-compose.prod.yml build`
4. Apply the migrations (step 2 above), then reapply `infrastructure/grants.sql`.
5. `docker compose -f docker-compose.prod.yml up -d`

The site is unavailable for a short time while the containers are replaced.

## Rollback

Prefer a forward fix. Never drop tables to roll back. Migration 002 refuses to downgrade.

1. Stop the job runners: `docker compose -f docker-compose.prod.yml stop publisher worker`
2. Check that the previous release works with the current database schema. If it does not, restore the database backup first.
3. Check that the old images are still on the VM: `docker image ls civic-ai-api` and `docker image ls civic-ai-web`.
4. Set `RELEASE` in `.env` back to the previous tag.
5. `docker compose -f docker-compose.prod.yml up -d --no-build`

`--no-build` matters here. Without it, a missing old image would be rebuilt from the new code under the old tag.

## Scaling

- More workers: `docker compose -f docker-compose.prod.yml up -d --scale worker=3`. Pass the same `--scale` on every later `up`, or Compose goes back to one worker.
- Never scale `beat` or `publisher`. The stack is built for exactly one of each.
- Do not scale `api`, because the worker is tied to the one API container. For more API capacity, raise `--workers` in the `api` command.
- Each backend process keeps a pool of up to 6 database connections, and AI jobs open extra connections of their own. Check the total against your Supabase pooler limit before you add workers.

## Health checks

- `https://<domain>/health/live` returns `{"status":"live"}` when the API answers.
- `https://<domain>/health/ready` returns `{"database":"ready","queue":"ready"}`. `"queue":"degraded"` means the API cannot reach Redis. HTTP 503 means it cannot reach the database.
- `docker compose -f docker-compose.prod.yml ps` shows every container. `api`, `worker` and `redis` also report a health status.
- `docker compose -f docker-compose.prod.yml logs --tail 100 <service>` shows recent log lines.

## Things to know

- The worker uses the API container's network. If the API container restarts on its own, or the VM reboots, the worker can lose its network or fail to start. `ps` then shows it as `unhealthy` or exited. Fix it with `docker compose -f docker-compose.prod.yml up -d`, then `docker compose -f docker-compose.prod.yml restart worker`.
- After you edit `infrastructure/Caddyfile`: `docker compose -f docker-compose.prod.yml restart web`.
- After you change `SITE_DOMAIN` or a `VITE_` value: run `build`, then `up -d`.
- Redis has a password and no host port. Do not publish one. After you change `REDIS_PASSWORD`, run `up -d` so that every service gets the new value.

## Twilio WhatsApp webhook

1. In the Twilio console, set the incoming message webhook to `https://<domain>/webhooks/whatsapp/twilio` with method POST.
2. In `.env`, set `WHATSAPP_WEBHOOK_URL` to exactly that URL. Also set `WHATSAPP_ENABLED=true`, `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN` and `TWILIO_WHATSAPP_FROM`. Then run `up -d` again.
3. Twilio signs each request with the URL, so a different host, scheme or path gives HTTP 403. HTTP 503 means WhatsApp is off or a Twilio value is missing.
4. Buttons and lists need a Twilio account that is not on Trial. On a Trial account the service replies in plain text with numbered choices. After you upgrade the account, create the templates with `docker compose -f docker-compose.prod.yml exec api python -m app.modules.whatsapp_ui sync`.

Leave `WHATSAPP_QUEUE` at `notifications`, because the worker reads only the three queues listed above. Migration 011 and the reapplied grants must be in place.

## Backups

- The database and uploaded files live in Supabase. Back them up there and test a restore before each release.
- `redis_data` holds jobs that are queued but not finished. It survives restarts and `down`, but not `down -v`. Never run `down -v` in production.
- `caddy_data` holds the HTTPS certificates. Caddy gets new ones if the volume is lost.
- Keep a private copy of `.env`. It is not in any image or volume.
