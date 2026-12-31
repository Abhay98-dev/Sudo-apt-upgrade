# CivicAI

See the [Member A guide](docs/MEMBER_A.md) for live policy V2–V4, escalation, chat, migration order and demo commands.

**New to the team?** Read the [CivicAI team guide](TEAM_GUIDE.md) for the project idea, role walkthrough, local setup, demo script and submission checklist.

For the official six-agent workflow start with the [independent audit](docs/POST_IMPLEMENTATION_AUDIT.md), [setup and replay](docs/DEMO_GUIDE.md) and [compliance matrix](docs/PS_COMPLIANCE_MATRIX.md). Keep existing environment files. The official catalog requires an explicit import.
A multilingual municipal grievance portal for synthetic development. Citizens submit reports and track their own timeline. Reviewers triage ambiguous or restricted reports. Officers document work and resolutions. Administrators manage routing rules, capacity and deadlines.

**Local development build.** Use synthetic records only. Hosted deployment remains unverified.

## Start

See [deployment and live checks](docs/DEPLOYMENT.md) for the official import, credential checks and remaining external steps.

Install Python 3.13 or 3.14, uv, Node 22.12+, npm and Docker Compose. Follow [development setup](docs/DEVELOPMENT_SETUP.md) for the development database, Auth and staff roles. The commands below migrate the configured database and activate V1 on a fresh installation. Skip the V1 import if a later version is active. Confirm the target is a synthetic development project and back it up before proceeding.

```bash
test -f .env || cp .env.example .env
test -f frontend/.env || cp frontend/.env.example frontend/.env
# Configure missing settings before continuing. Keep external calls off for this demo.
export AI_ENABLED=false AUTO_ROUTE=false AUTO_LINK=false AUTO_RESOLUTION=false
export FALLBACK_ENABLED=false SPEECH_API_KEY='' SMTP_HOST='' LANGFUSE_ENABLED=false
(cd backend && uv sync --frozen && uv run python -m app.preflight)
(cd backend && uv run alembic upgrade head && uv run python -m app.catalog validate && \
  uv run python -m app.catalog import && uv run python -m app.preflight --database)
# Check for head 014 and 30 categories on a new V1 installation.
./infrastructure/dev.sh
```

Open [the portal](http://localhost:5173) and [API documentation](http://localhost:8000/docs). Use the [role walkthrough](docs/DEMO_GUIDE.md#role-walkthrough) to set up reviewers, officers and administrators. In another terminal run `./infrastructure/smoke.sh`. Local Redis stays up when the application exits. Stop it with `docker compose -f docker-compose.dev.yml stop redis`.

## Test without hosted credentials

With Docker, uv, Chrome and Node available, run `./infrastructure/check.sh`. This starts an isolated test database and exercises both the manual and graph-assisted browser flows. The test harness supplies signed synthetic identities and deterministic model results. The application has no test login or simulated provider switch.

## Project records

- [Milestone and task ledger](docs/IMPLEMENTATION_PROGRESS.md) · [Results and reproduction](docs/TESTING.md) · [Known limitations](docs/KNOWN_ISSUES.md)
- [Architecture](docs/ARCHITECTURE.md) · [Decisions](docs/DECISIONS.md) · [Database](docs/DATABASE.md) · [AI workflow](docs/AI_WORKFLOW.md)
- [API](docs/API.md) · [Security and retention](docs/SECURITY.md) · [Deployment handoff](docs/DEPLOYMENT.md)

License and contributor access await a team decision. No redistribution license is granted here.
