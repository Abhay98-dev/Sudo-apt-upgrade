# CivicAI · HackFusion 4.0

CivicAI helps residents report civic problems **through the web portal or WhatsApp** and follow them through repair, verification and dispute. A report about a burst pipe can create work for three departments. The water and electrical teams can start immediately, the road crew waits for the pipe repair, and the citizen keeps one tracking reference.

[Project overview](Sudo_apt_upgrade/02_Documentation/Project_Overview.pdf) · [Architecture](Sudo_apt_upgrade/02_Documentation/Architecture_Diagram.png) · [19 demo screens](Sudo_apt_upgrade/03_Demo/Screenshots/README.md) · [Test cases](Sudo_apt_upgrade/04_Test_Cases/Test_Cases.pdf) · [Setup](Sudo_apt_upgrade/06_Setup_Instructions/Installation_Guide.md) · [Original presentation](Sudo_apt_upgrade/05_Presentation/Project_Presentation.pptx)

![CivicAI operations dashboard with case counts and department workload](Sudo_apt_upgrade/03_Demo/Screenshots/17-admin-operations.png)

## What happens after a report

1. **Intake and confirmation.** Residents use English, Hindi or Marathi, including supported Latin-script phrases. The portal accepts text, a map pin, photos and optional voice. A WhatsApp conversation can collect the same issue, ask follow-up questions and present a summary. The citizen confirms before registration.
2. **Background processing.** PostgreSQL commits the case and its pending work together. A publisher queues due event IDs through Redis. Celery handles analysis, notifications and follow-up work outside the registration request. Workers use leases and processed-action records to handle retries. Beat schedules deadline checks and reminders. A tracking reference can exist while triage is still running.
3. **A decision with evidence.** Six software agents share one workflow. Intake prepares a draft. Case Memory retrieves relevant history. Duplicate Intelligence compares open incidents, assets and locations. Decision Policy checks rules and capacity. Predictive Intelligence estimates SLA risk. Action Execution applies an authorized action or pauses for review. LangGraph saves checkpoints in PostgreSQL.
4. **Human control.** An eligible routine report can be assigned automatically when enabled. Missing evidence, ambiguous matches or protected content can require review. A verified answer may resolve an allowlisted information request. Physical work requires field action. The trail distinguishes human, administrative, system and AI decisions.
5. **Feedback and prevention.** A citizen can confirm the outcome, rate it or dispute it. Eligible high-rated closures can add privacy-screened advisory examples. These examples do not vote in the official routing score. A reopened case can withdraw its example. Separate repairs at the same location can justify a preventive inspection.

### Try a WhatsApp complaint

Send **Irregular water supply in Nanded for 3 days** to the configured Twilio WhatsApp sender. Answer any missing questions, review the summary and reply **YES**. Use **status** followed by the returned GRV reference, or **my reports**. Clarifications, status updates and feedback can stay in the conversation. The [Twilio setup](Sudo_apt_upgrade/06_Setup_Instructions/Environment_Configuration.md) covers the signed HTTPS webhook, sender configuration, templates and text fallback. No private sender credentials are bundled.

## Who operates the system

| Role | Where to start | What to demonstrate |
| --- | --- | --- |
| Citizen | My reports, Chat, New report or WhatsApp | Confirm details, track a case, answer questions, give feedback or dispute a resolution. |
| Reviewer | Work queue and Reviews | Inspect a proposal, clarify, reroute, split tasks and approve or return evidence. Restricted work requires separate clearance. |
| Officer | Work queue and My tasks | Start assigned work, respect dependencies, submit evidence, document resolution and review hotspot recommendations. |
| Administrator | Administration | Check workload, staff departments, review policies, inspect delivery records and manage escalation coverage. |

## All seven extensions

Each row identifies a demonstration and its automated checks. Test filenames below are relative to [backend tests](Sudo_apt_upgrade/01_Source_Code/Backend/tests/) unless another path is shown.

| Extension | Demonstration and expected behavior | Evidence |
| --- | --- | --- |
| 01 · Live policy | Keep Nanded C001 open from V1 through V4. The reference and original age survive the new owner, deadline and intake fields. Invalid snapshots fail safely. | [Policy screen](Sudo_apt_upgrade/03_Demo/Screenshots/18-policy-preview.png) · [test_policy_versions.py](Sudo_apt_upgrade/01_Source_Code/Backend/tests/test_policy_versions.py) |
| 02 · Adversarial input | A water complaint asking for admin rights remains a service issue. Embedded commands and unsafe history cannot grant permissions. | [test_guard.py](Sudo_apt_upgrade/01_Source_Code/Backend/tests/test_guard.py) · [test_agents.py](Sudo_apt_upgrade/01_Source_Code/Backend/tests/test_agents.py) |
| 03 · Cross-department work | The road task waits for water repair. A transfer loop without progress stops and escalates. Required work gates resolution. | [Transfer history](Sudo_apt_upgrade/03_Demo/Screenshots/09-transfer-loop.png) · [test_tasks.py](Sudo_apt_upgrade/01_Source_Code/Backend/tests/test_tasks.py) |
| 04 · Field verification | Reuse the intake photo as repair proof. Review the warning, request another image and record an explicit decision. | [Evidence review](Sudo_apt_upgrade/03_Demo/Screenshots/11-evidence-review.png) · [test_field_checks.py](Sudo_apt_upgrade/01_Source_Code/Backend/tests/test_field_checks.py) |
| 05 · Poor connectivity and silence | Retry a lost response with the same submission. One case remains. Missed replies trigger reminders and flags without automatic closure. | [Browser retries](Sudo_apt_upgrade/01_Source_Code/Other_Files/tests/e2e/test_draft.py) · [test_silence.py](Sudo_apt_upgrade/01_Source_Code/Backend/tests/test_silence.py) |
| 06 · Hotspots | Separate many reports of one fault from repeated failures after repairs. Inspect cited incidents and record an inspection decision. | [Recommendation](Sudo_apt_upgrade/03_Demo/Screenshots/19-hotspot-inspection.png) · [test_person_c.py](Sudo_apt_upgrade/01_Source_Code/Backend/tests/test_person_c.py) |
| 07 · Disputes and SLA | Exercise duty officer, supervisor and senior handoffs. Preserve the reason and history. Route missing coverage for human attention. | [test_ladder.py](Sudo_apt_upgrade/01_Source_Code/Backend/tests/test_ladder.py) |

## Technology and data

![Two entry points, durable case storage, asynchronous queues and human review](Sudo_apt_upgrade/02_Documentation/Architecture_Diagram.png)

| Layer | Technology and purpose | Implementation |
| --- | --- | --- |
| Browser | React, TypeScript and Vite for role views. Tailwind for styling, TanStack Query for server data, i18next for translations, Leaflet for maps and Recharts for dashboards. | [Frontend](Sudo_apt_upgrade/01_Source_Code/Frontend/src/) |
| API and identity | FastAPI, Pydantic, Supabase Auth, JWT checks and database memberships enforce scoped actions. Private media uses Supabase Storage. | [Core](Sudo_apt_upgrade/01_Source_Code/Backend/app/core/) · [Workflows](Sudo_apt_upgrade/01_Source_Code/Backend/app/modules/) |
| Decision support | LangGraph, Gemini when configured, local language and rule checks, pgvector similarity and PostGIS proximity. | [AI modules](Sudo_apt_upgrade/01_Source_Code/Backend/app/ai/) |
| Durable work | PostgreSQL, SQLAlchemy, psycopg and Alembic support transactional updates and migrations. Redis, Celery and Beat distribute work and schedule scans. | [Database](Sudo_apt_upgrade/01_Source_Code/Database/) · [Worker](Sudo_apt_upgrade/01_Source_Code/Backend/app/workers/jobs.py) |
| Delivery and inspection | Twilio WhatsApp, in-app inbox, optional SMTP, simulated work orders and optional filtered Langfuse traces. | [WhatsApp](Sudo_apt_upgrade/01_Source_Code/Backend/app/modules/whatsapp_flow.py) · [Telemetry](Sudo_apt_upgrade/01_Source_Code/Backend/app/ai/telemetry.py) |

The [official V1 dataset](Sudo_apt_upgrade/01_Source_Code/Other_Files/datasets/official/) contains **30 categories, 20 departments and 800 synthetic historical references**. Catalog validation and import establish versioned database records. Retrieval uses eligible history only. CSV row count is not vector coverage. The live policy snapshots V2–V4 contain 40, 50 and 60 categories. Keep existing vectors with their model and source version. The submission contains neither a database dump nor a teammate's index.

## Run locally

The [submission folder](Sudo_apt_upgrade/) follows the required six-part layout. This Git checkout already has the runnable directories at its root. Check the portable copy with `python3 Sudo_apt_upgrade/01_Source_Code/prepare.py --check .`.

For the automated demonstration use a fresh tree with Docker Compose, Python 3.13 or 3.14, uv, Node 22.12+, npm and Google Chrome. Reserve ports 6379, 55439, 15173 and 18111. Use a clean shell without hosted credentials.

```bash
export COMPOSE_PROJECT_NAME=civicreplay
./infrastructure/check.sh
docker compose -f docker-compose.dev.yml --profile test stop
```

For interactive use follow the [installation guide](Sudo_apt_upgrade/06_Setup_Instructions/Installation_Guide.md). Configure the private root .env and public frontend/.env from the examples. Check the database before migrating to head 014. Import V1 only on a fresh target. Start `./infrastructure/dev.sh`, open [localhost:5173](http://localhost:5173) and use `./infrastructure/smoke.sh` in another shell. Staff sign in once before an operator grants a role and an administrator assigns officer capacity.

## Verification and limitations

On 31 December 2026 the local check on application revision `1b37f50` passed ESLint, the frontend build, Ruff, migration setup, **653 backend tests and 13 browser tests**. One live AI test was skipped. A temporary test copy captured additional screenshots. The [sample data](Sudo_apt_upgrade/04_Test_Cases/Sample_Test_Data/README.md) and [test report](Sudo_apt_upgrade/04_Test_Cases/Test_Cases.pdf) explain reproduction.

- Browser runs use synthetic identities and storage. Twilio tests exercise registration, retries, status and fallback with simulated transport. No live phone delivery, SMTP inbox or hosted authentication was verified in this run.
- Gemini, speech, vector coverage on the teammate's machine and a public Langfuse trace require separate verification. Enable automatic decisions only with the required policy, staffing and evidence. The default work-order receiver simulates a department.
- npm reported two moderate advisories during the local installation. Review those dependencies before deployment. This package is intended for synthetic evaluation. Hosted deployment and production readiness remain unverified.

[System requirements](Sudo_apt_upgrade/06_Setup_Instructions/Requirements.txt) · [Environment variables](Sudo_apt_upgrade/06_Setup_Instructions/Environment_Configuration.md) · [Operator rehearsal](Sudo_apt_upgrade/01_Source_Code/Other_Files/docs/JUDGING.md) · [Release checks](Sudo_apt_upgrade/02_Documentation/Submission_Checklist.md)


## Further reading

[Architecture](docs/ARCHITECTURE.md) · [Agent contracts](docs/MULTI_AGENT_ARCHITECTURE.md) · [API](docs/API.md) · [Database](docs/DATABASE.md) · [Security](docs/SECURITY.md) · [Deployment](docs/DEPLOYMENT.md) · [Team guide](TEAM_GUIDE.md)

Earlier engineering records describe their respective milestones. Use the submission guides for this snapshot. License and contributor access await a team decision. No redistribution license is granted here.
