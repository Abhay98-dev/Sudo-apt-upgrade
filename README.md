# CivicAI

A multilingual municipal grievance portal for synthetic development. Citizens submit reports and track their own timeline. Reviewers triage ambiguous or restricted reports. Officers document work and resolutions. Administrators manage routing rules, capacity and deadlines.

**Local development build.** Use synthetic records only. No external deployment or team repository has been created.

## Start

Install Python 3.13 or 3.14, uv, Node 22.12+, npm and Docker Compose. Create the two local configuration files and follow [development setup](docs/DEVELOPMENT_SETUP.md) for the development database, Auth and staff roles.

```bash
cp .env.example .env
cp frontend/.env.example frontend/.env
# Configure the two files before continuing.
./infrastructure/dev.sh
```

Open [the portal](http://localhost:5173) and [API documentation](http://localhost:8000/docs). In another terminal run `./infrastructure/smoke.sh`. Local Redis stays up when the application exits. Stop it with `docker compose -f docker-compose.dev.yml stop redis`.

## Test without hosted credentials

With Docker, uv, Chrome and Node available, run `./infrastructure/check.sh`. This starts an isolated test database and exercises both the manual and graph-assisted browser flows. The test harness supplies signed synthetic identities and deterministic model results. The application has no test login or simulated provider switch.

## Project records

- [Milestone and task ledger](docs/IMPLEMENTATION_PROGRESS.md) · [Results and reproduction](docs/TESTING.md) · [Known limitations](docs/KNOWN_ISSUES.md)
- [Architecture](docs/ARCHITECTURE.md) · [Decisions](docs/DECISIONS.md) · [Database](docs/DATABASE.md) · [AI workflow](docs/AI_WORKFLOW.md)
- [API](docs/API.md) · [Security and retention](docs/SECURITY.md) · [Deployment handoff](docs/DEPLOYMENT.md)

License and contributor access await a team decision. No redistribution license is granted here.
