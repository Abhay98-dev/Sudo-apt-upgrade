# CivicAI · HackFusion 4.0

CivicAI helps residents report civic problems **through the web portal or WhatsApp** and follow them through repair, verification and dispute. A report about a burst pipe can create work for three departments. The water and electrical teams can start immediately, the road crew waits for the pipe repair, and the citizen keeps one tracking reference.

[Project overview](Project_Overview.pdf) · [Architecture](Architecture_Diagram.png) · [19 demo screens](../03_Demo/Screenshots/README.md) · [Test cases](../04_Test_Cases/Test_Cases.pdf) · [Setup](../06_Setup_Instructions/Installation_Guide.md) · [Original presentation](../05_Presentation/Project_Presentation.pptx)

![CivicAI operations dashboard with case counts and department workload](../03_Demo/Screenshots/17-admin-operations.png)

## What happens after a report

1. **Intake and confirmation.** Residents use English, Hindi or Marathi, including supported Latin-script phrases. The portal accepts text, a map pin, photos and optional voice. A WhatsApp conversation can collect the same issue, ask follow-up questions and present a summary. The citizen confirms before registration.
2. **Background processing.** PostgreSQL commits the case and its pending work together. A publisher queues due event IDs through Redis. Celery handles analysis, notifications and follow-up work outside the registration request. Workers use leases and processed-action records to handle retries. Beat schedules deadline checks and reminders. A tracking reference can exist while triage is still running.
3. **A decision with evidence.** Six software agents share one workflow. Intake prepares a draft. Case Memory retrieves relevant history. Duplicate Intelligence compares open incidents, assets and locations. Decision Policy checks rules and capacity. Predictive Intelligence estimates SLA risk. Action Execution applies an authorized action or pauses for review. LangGraph saves checkpoints in PostgreSQL.
4. **Human control.** An eligible routine report can be assigned automatically when enabled. Missing evidence, ambiguous matches or protected content can require review. A verified answer may resolve an allowlisted information request. Physical work requires field action. The trail distinguishes human, administrative, system and AI decisions.
5. **Feedback and prevention.** A citizen can confirm the outcome, rate it or dispute it. Eligible high-rated closures can add privacy-screened advisory examples. These examples do not vote in the official routing score. A reopened case can withdraw its example. Separate repairs at the same location can justify a preventive inspection.

### Try a WhatsApp complaint

Send **Irregular water supply in Nanded for 3 days** to the configured Twilio WhatsApp sender. Answer any missing questions, review the summary and reply **YES**. Use **status** followed by the returned GRV reference, or **my reports**. Clarifications, status updates and feedback can stay in the conversation. The [Twilio setup](../06_Setup_Instructions/Environment_Configuration.md) covers the signed HTTPS webhook, sender configuration, templates and text fallback. No private sender credentials are bundled.

## Who operates the system

| Role | Where to start | What to demonstrate |
| --- | --- | --- |
| Citizen | My reports, Chat, New report or WhatsApp | Confirm details, track a case, answer questions, give feedback or dispute a resolution. |
| Reviewer | Work queue and Reviews | Inspect a proposal, clarify, reroute, split tasks and approve or return evidence. Restricted work requires separate clearance. |
| Officer | Work queue and My tasks | Start assigned work, respect dependencies, submit evidence, document resolution and review hotspot recommendations. |
| Administrator | Administration | Check workload, staff departments, review policies, inspect delivery records and manage escalation coverage. |

## All seven extensions

Each row identifies a demonstration and its automated checks. Test filenames below are relative to [backend tests](../01_Source_Code/Backend/tests/) unless another path is shown.

| Extension | Demonstration and expected behavior | Evidence |
| --- | --- | --- |
| 01 · Live policy | Keep Nanded C001 open from V1 through V4. The reference and original age survive the new owner, deadline and intake fields. Invalid snapshots fail safely. | [Policy screen](../03_Demo/Screenshots/18-policy-preview.png) · [test_policy_versions.py](../01_Source_Code/Backend/tests/test_policy_versions.py) |
| 02 · Adversarial input | A water complaint asking for admin rights remains a service issue. Embedded commands and unsafe history cannot grant permissions. | [test_guard.py](../01_Source_Code/Backend/tests/test_guard.py) · [test_agents.py](../01_Source_Code/Backend/tests/test_agents.py) |
| 03 · Cross-department work | The road task waits for water repair. A transfer loop without progress stops and escalates. Required work gates resolution. | [Transfer history](../03_Demo/Screenshots/09-transfer-loop.png) · [test_tasks.py](../01_Source_Code/Backend/tests/test_tasks.py) |
| 04 · Field verification | Reuse the intake photo as repair proof. Review the warning, request another image and record an explicit decision. | [Evidence review](../03_Demo/Screenshots/11-evidence-review.png) · [test_field_checks.py](../01_Source_Code/Backend/tests/test_field_checks.py) |
| 05 · Poor connectivity and silence | Retry a lost response with the same submission. One case remains. Missed replies trigger reminders and flags without automatic closure. | [Browser retries](../01_Source_Code/Other_Files/tests/e2e/test_draft.py) · [test_silence.py](../01_Source_Code/Backend/tests/test_silence.py) |
| 06 · Hotspots | Separate many reports of one fault from repeated failures after repairs. Inspect cited incidents and record an inspection decision. | [Recommendation](../03_Demo/Screenshots/19-hotspot-inspection.png) · [test_person_c.py](../01_Source_Code/Backend/tests/test_person_c.py) |
| 07 · Disputes and SLA | Exercise duty officer, supervisor and senior handoffs. Preserve the reason and history. Route missing coverage for human attention. | [test_ladder.py](../01_Source_Code/Backend/tests/test_ladder.py) |

## Technology and data

![Two entry points, durable case storage, asynchronous queues and human review](Architecture_Diagram.png)

| Layer | Technology and purpose | Implementation |
| --- | --- | --- |
| Browser | React, TypeScript and Vite for role views. Tailwind for styling, TanStack Query for server data, i18next for translations, Leaflet for maps and Recharts for dashboards. | [Frontend](../01_Source_Code/Frontend/src/) |
| API and identity | FastAPI, Pydantic, Supabase Auth, JWT checks and database memberships enforce scoped actions. Private media uses Supabase Storage. | [Core](../01_Source_Code/Backend/app/core/) · [Workflows](../01_Source_Code/Backend/app/modules/) |
| Decision support | LangGraph, Gemini when configured, local language and rule checks, pgvector similarity and PostGIS proximity. | [AI modules](../01_Source_Code/Backend/app/ai/) |
| Durable work | PostgreSQL, SQLAlchemy, psycopg and Alembic support transactional updates and migrations. Redis, Celery and Beat distribute work and schedule scans. | [Database](../01_Source_Code/Database/) · [Worker](../01_Source_Code/Backend/app/workers/jobs.py) |
| Delivery and inspection | Twilio WhatsApp, in-app inbox, optional SMTP, simulated work orders and optional filtered Langfuse traces. | [WhatsApp](../01_Source_Code/Backend/app/modules/whatsapp_flow.py) · [Telemetry](../01_Source_Code/Backend/app/ai/telemetry.py) |

The [official V1 dataset](../01_Source_Code/Other_Files/datasets/official/) contains **30 categories, 20 departments and 800 synthetic historical references**. Catalog validation and import establish versioned database records. Retrieval uses eligible history only. CSV row count is not vector coverage. The live policy snapshots V2–V4 contain 40, 50 and 60 categories. Keep existing vectors with their model and source version. The submission contains neither a database dump nor a teammate's index.

## Run locally

If you received only the submission folder, start inside the team folder and restore the conventional working paths first. Use a new destination.

```bash
python3 01_Source_Code/prepare.py ../civicai-demo
cd ../civicai-demo
```

In a full Git checkout, run directly from the repository root.

For the automated demonstration use a fresh tree with Docker Compose, Python 3.13 or 3.14, uv, Node 22.12+, npm and Google Chrome. Reserve ports 6379, 55439, 15173 and 18111. Use a clean shell without hosted credentials.

```bash
export COMPOSE_PROJECT_NAME=civicreplay
./infrastructure/check.sh
docker compose -f docker-compose.dev.yml --profile test stop
```

For interactive use follow the [installation guide](../06_Setup_Instructions/Installation_Guide.md). Configure the private root .env and public frontend/.env from the examples. Check the database before migrating to head 014. Import V1 only on a fresh target. Start `./infrastructure/dev.sh`, open [localhost:5173](http://localhost:5173) and use `./infrastructure/smoke.sh` in another shell. Staff sign in once before an operator grants a role and an administrator assigns officer capacity.

## Verification and limitations

On 31 December 2026 the local check on application revision `1b37f50` passed ESLint, the frontend build, Ruff, migration setup, **653 backend tests and 13 browser tests**. One live AI test was skipped. A temporary test copy captured additional screenshots. The [sample data](../04_Test_Cases/Sample_Test_Data/README.md) and [test report](../04_Test_Cases/Test_Cases.pdf) explain reproduction.

- Browser runs use synthetic identities and storage. Twilio tests exercise registration, retries, status and fallback with simulated transport. No live phone delivery, SMTP inbox or hosted authentication was verified in this run.
- Gemini, speech, vector coverage on the teammate's machine and a public Langfuse trace require separate verification. Enable automatic decisions only with the required policy, staffing and evidence. The default work-order receiver simulates a department.
- npm reported two moderate advisories during the local installation. Review those dependencies before deployment. This package is intended for synthetic evaluation. Hosted deployment and production readiness remain unverified.

[System requirements](../06_Setup_Instructions/Requirements.txt) · [Environment variables](../06_Setup_Instructions/Environment_Configuration.md) · [Operator rehearsal](../01_Source_Code/Other_Files/docs/JUDGING.md) · [Release checks](../02_Documentation/Submission_Checklist.md)
