[civicai_readme_1.md](https://github.com/user-attachments/files/37041605/civicai_readme_1.md)
# 🏛️ CivicAI · HackFusion 4.0

**Team:** `Sudo_apt_upgrade`  
**Multilingual, Agentic Civic Grievance Redressal via Web Portal & WhatsApp**

![Python](https://img.shields.io/badge/Python-3.13%2F3.14-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-0.115+-009688?logo=fastapi&logoColor=white)
![React](https://img.shields.io/badge/React-19-61DAFB?logo=react&logoColor=black)
![TypeScript](https://img.shields.io/badge/TypeScript-5.9-3178C6?logo=typescript&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-17%20%2B%20PostGIS%20%2B%20pgvector-4169E1?logo=postgresql&logoColor=white)
![LangGraph](https://img.shields.io/badge/LangGraph-6--Agent%20Workflow-1C3C3C)
![Tests](https://img.shields.io/badge/Tests-653%20Backend%20%2B%2013%20E2E%20Passed-2EA44F)

> **Quick Links:** [Project Overview (PDF)](Sudo_apt_upgrade/02_Documentation/Project_Overview.pdf) · [Architecture Diagram](Sudo_apt_upgrade/02_Documentation/Architecture_Diagram.png) · [19 Demo Screenshots](Sudo_apt_upgrade/03_Demo/Screenshots/README.md) · [Test Cases (PDF)](Sudo_apt_upgrade/04_Test_Cases/Test_Cases.pdf) · [Sample Test Data](Sudo_apt_upgrade/04_Test_Cases/Sample_Test_Data/README.md) · [Presentation (PPTX)](Sudo_apt_upgrade/05_Presentation/Project_Presentation.pptx) · [Installation Guide](Sudo_apt_upgrade/06_Setup_Instructions/Installation_Guide.md)

![CivicAI Operations Dashboard](Sudo_apt_upgrade/03_Demo/Screenshots/17-admin-operations.png)

---

## ✨ Project Overview & Core Features

**CivicAI** enables residents to report civic issues **through the web portal or WhatsApp** and track them through triage, cross-department repair, field photo verification, and dispute escalation.

A single report about a burst water pipe can coordinate work across three departments: the **water** and **electrical** teams start immediately, the **road crew** waits until the pipe repair is complete, and the citizen keeps **one unified tracking reference** (`GRV-...`).

* 🌐 **Multilingual Intake:** Supports English, Hindi, Marathi, and Latin-script (Hinglish/Marathi) phrases via text, confirmed map pins, photos, and optional voice transcription.
* 🤖 **6-Agent Decision Pipeline:** Combines LangGraph checkpoints, `pgvector` semantic similarity, PostGIS spatial proximity, and deterministic policy enforcement.
* 🛡️ **Human-in-the-Loop & Privacy First:** Protects sensitive/identity-hidden cases, neutralizes prompt-injection attempts, and provides a DPDP-aligned citizen consent & data privacy portal.
* 🔄 **Resilient Async Execution:** Transactional PostgreSQL outbox, Redis broker, Celery workers with expiring leases, and Celery Beat SLA/reminder scans.

---

## 📁 Submission Folder Structure

This repository follows the required **HackFusion 4.0** directory layout under `Sudo_apt_upgrade/`:

```text
Sudo_apt_upgrade/
├── 01_Source_Code/
│   ├── Frontend/                 # React 19, TypeScript, Vite, Tailwind, Leaflet, Recharts
│   ├── Backend/                  # FastAPI, LangGraph 6-agent pipeline, Celery, 653 pytest tests
│   ├── Database/                 # Alembic migrations (001–014), grants.sql, storage.sql
│   ├── Other_Files/              # Docker Compose, Caddyfile, datasets (V1–V4), E2E & load tests
│   ├── prepare.py                # Verifies SHA256SUMS & reconstructs standard runtime paths
│   └── SHA256SUMS                # Integrity manifest for all source files
├── 02_Documentation/
│   ├── README.md                 # Documentation copy of this guide
│   ├── Project_Overview.pdf      # Complete project overview
│   ├── Architecture_Diagram.png  # System architecture visual
│   └── Submission_Checklist.md   # Evaluation handoff & verification ledger
├── 03_Demo/
│   └── Screenshots/              # 19 annotated portal walkthrough screenshots
├── 04_Test_Cases/
│   ├── Test_Cases.pdf            # Detailed test report & verification matrix
│   └── Sample_Test_Data/         # V1 CSVs, scenarios.json, synthetic field-check JPEGs
├── 05_Presentation/
│   └── Project_Presentation.pptx # Team presentation deck
└── 06_Setup_Instructions/
    ├── Installation_Guide.md     # Step-by-step automated & interactive setup
    ├── Requirements.txt          # System & lockfile requirements
    └── Environment_Configuration.md # Complete environment variable & Twilio guide
```

---

## 🏗️ System Architecture

![CivicAI System Architecture](Sudo_apt_upgrade/02_Documentation/Architecture_Diagram.png)

### End-to-End Report Workflow

```mermaid
flowchart LR
    A[Citizen<br/>Web / WhatsApp] -->|Draft & Confirm| B[FastAPI + PostgreSQL<br/>Transactional Outbox]
    B -->|Outbox Publisher| C[Redis + Celery Workers]
    C --> D{LangGraph<br/>6-Agent Workflow}
    D -->|Routine & Confident| E[Auto-Assign /<br/>Verified Answer]
    D -->|Ambiguous / Protected /<br/>Duplicate| F[Human Review<br/>PostgresSaver Interrupt]
    F -->|Approve / Modify / Clarify| E
    E --> G[Field Work &<br/>Photo Verification]
    G --> H[Citizen Close / Rate<br/>or Dispute Escalation]
```

### The Six Collaborating Agents

| # | Agent | Responsibility | Implementation |
| --- | --- | --- | --- |
| **1** | **Intake** | Language & sensitivity detection, local/semantic classification, missing-field prompts, versioned drafts | [`ai/intake.py`](Sudo_apt_upgrade/01_Source_Code/Backend/app/ai/intake.py) |
| **2** | **Case Memory** | Ranks screened historical precedents (`pgvector` + full-text) and advisory citizen-confirmed closures | [`ai/agents.py`](Sudo_apt_upgrade/01_Source_Code/Backend/app/ai/agents.py) · [`ai/learning.py`](Sudo_apt_upgrade/01_Source_Code/Backend/app/ai/learning.py) |
| **3** | **Duplicate Intelligence** | Compares nearby open PostGIS incidents by distance, asset ID, recency, and semantic similarity | [`ai/agents.py`](Sudo_apt_upgrade/01_Source_Code/Backend/app/ai/agents.py) · [`modules/routing.py`](Sudo_apt_upgrade/01_Source_Code/Backend/app/modules/routing.py) |
| **4** | **Decision & Policy** | Enforces active catalog rules, taluka overrides, priority floors, clearance, and officer capacity | [`ai/agents.py`](Sudo_apt_upgrade/01_Source_Code/Backend/app/ai/agents.py) · [`modules/policy.py`](Sudo_apt_upgrade/01_Source_Code/Backend/app/modules/policy.py) |
| **5** | **Predictive Intelligence** | Estimates duration quartiles adjusted for officer load; triggers preventive SLA warnings | [`ai/monitor.py`](Sudo_apt_upgrade/01_Source_Code/Backend/app/ai/monitor.py) · [`modules/sla.py`](Sudo_apt_upgrade/01_Source_Code/Backend/app/modules/sla.py) |
| **6** | **Action Execution** | Revalidates state under DB locks, commits assignments/reviews/verified answers, and queues delivery | [`modules/reviews.py`](Sudo_apt_upgrade/01_Source_Code/Backend/app/modules/reviews.py) · [`modules/dispatch.py`](Sudo_apt_upgrade/01_Source_Code/Backend/app/modules/dispatch.py) |

### Role-Based Workspaces

| Role | Entry Points | Key Capabilities |
| --- | --- | --- |
| **Citizen** | My Reports, Chat, New Report, WhatsApp | Draft & confirm reports, track timelines, answer clarifications, manage privacy/consent, rate, close, or dispute. |
| **Reviewer** | Work Queue, Reviews | Inspect AI proposals & evidence, approve/modify/clarify/reject, split cross-department tasks, approve/reject repair photos. |
| **Officer** | Work Queue, My Tasks | Start assigned work, respect task dependencies, upload repair evidence, resolve cases, review hotspot inspections. |
| **Administrator** | Administration, Live Policies | Monitor workload & SLA alerts, manage officer rosters & escalation tiers, activate V1–V4 policies, inspect deliveries. |

---

## 🧩 Implementation of All 7 Extensions

Every extension is implemented end-to-end and backed by automated tests and visual evidence:

| Extension | Implementation & Expected Behavior | Visual & Automated Evidence |
| --- | --- | --- |
| **01 · Live Policy Updates** | Upgrade Nanded `C001` from **V1 → V4** live. Preserves tracking ID and original age while updating owner, SLA, and required fields. Invalid snapshots fail safely with row-level errors. | [Policy Screen](Sudo_apt_upgrade/03_Demo/Screenshots/18-policy-preview.png) · [`test_policy_versions.py`](Sudo_apt_upgrade/01_Source_Code/Backend/tests/test_policy_versions.py) |
| **02 · Adversarial Input** | A water complaint asking for admin rights remains a normal water case. Embedded commands and unsafe retrieved history are logged (`instruction.ignored`) and never grant permissions or alter status. | [`test_guard.py`](Sudo_apt_upgrade/01_Source_Code/Backend/tests/test_guard.py) · [`test_agents.py`](Sudo_apt_upgrade/01_Source_Code/Backend/tests/test_agents.py) |
| **03 · Cross-Department Work** | Linked task DAGs (road crew waits for water pipe repair). Unchanged `A → B → A` transfer loops stop and escalate to a senior officer. Open required tasks block case resolution. | [Transfer Loop](Sudo_apt_upgrade/03_Demo/Screenshots/09-transfer-loop.png) · [`test_tasks.py`](Sudo_apt_upgrade/01_Source_Code/Backend/tests/test_tasks.py) |
| **04 · Field Verification** | Pure-Pillow EXIF, perceptual dHash, crop, and sharpness checks flag reused or cropped repair photos for human review without accusing missing-EXIF uploads of fraud. | [Evidence Review](Sudo_apt_upgrade/03_Demo/Screenshots/11-evidence-review.png) · [`test_field_checks.py`](Sudo_apt_upgrade/01_Source_Code/Backend/tests/test_field_checks.py) |
| **05 · Poor Connectivity & Silence** | Offline/lost-response retries register exactly one case via idempotency keys. Silent citizens receive reminders and reviewer flags—silence never auto-closes a case. | [`test_draft.py`](Sudo_apt_upgrade/01_Source_Code/Other_Files/tests/e2e/test_draft.py) · [`test_silence.py`](Sudo_apt_upgrade/01_Source_Code/Backend/tests/test_silence.py) |
| **06 · Recurring Hotspots** | Separates duplicate reports of one incident from repeated failures after repairs. Generates root-cause hypotheses with uncertainty notes for officer inspection review. | [Hotspot Screen](Sudo_apt_upgrade/03_Demo/Screenshots/19-hotspot-inspection.png) · [`test_person_c.py`](Sudo_apt_upgrade/01_Source_Code/Backend/tests/test_person_c.py) |
| **07 · Disputes & SLA Ladder** | Duty Officer → Supervisor → Senior Officer handoffs on disputes or missed deadlines. Preserves full `deadline_history` and flags missing coverage for human intervention. | [`test_ladder.py`](Sudo_apt_upgrade/01_Source_Code/Backend/tests/test_ladder.py) |

---

## 🛠️ Technologies Used & Sample Data

| Layer | Technologies | Source |
| --- | --- | --- |
| **Frontend** | React 19, TypeScript, Vite, Tailwind CSS, TanStack Query, React Hook Form + Zod, i18next, Leaflet, Recharts | [`Frontend/src/`](Sudo_apt_upgrade/01_Source_Code/Frontend/src/) |
| **Backend & Auth** | FastAPI, Pydantic, Uvicorn, Supabase Auth (JWT/JWKS), Supabase Storage, Structlog | [`Backend/app/`](Sudo_apt_upgrade/01_Source_Code/Backend/app/) |
| **AI & Retrieval** | LangGraph, Gemini (text & 768-d embeddings), optional Groq/Ollama fallback, Lingua, RapidFuzz, Presidio | [`Backend/app/ai/`](Sudo_apt_upgrade/01_Source_Code/Backend/app/ai/) |
| **Data & Queues** | PostgreSQL 17, PostGIS, pgvector, SQLAlchemy 2, Alembic (head `014`), Redis 7.4, Celery & Beat | [`Database/`](Sudo_apt_upgrade/01_Source_Code/Database/) · [`workers/jobs.py`](Sudo_apt_upgrade/01_Source_Code/Backend/app/workers/jobs.py) |
| **Delivery & Tracing** | Twilio WhatsApp (interactive templates + text fallback), optional SMTP, mock work-order receiver, Langfuse | [`modules/whatsapp_twilio.py`](Sudo_apt_upgrade/01_Source_Code/Backend/app/modules/whatsapp_twilio.py) · [`ai/telemetry.py`](Sudo_apt_upgrade/01_Source_Code/Backend/app/ai/telemetry.py) |

### Test Cases & Sample Data
* **Test Report:** [`04_Test_Cases/Test_Cases.pdf`](Sudo_apt_upgrade/04_Test_Cases/Test_Cases.pdf)
* **Sample Data:** [`04_Test_Cases/Sample_Test_Data/`](Sudo_apt_upgrade/04_Test_Cases/Sample_Test_Data/README.md) — includes V1 `department_directory.csv` (20 departments), `grievance_category_master.csv` (30 categories), `scenarios.json` (all 7 extensions + WhatsApp), and synthetic before/after JPEGs.
* **Live Policy Snapshots:** [`datasets/policy/`](Sudo_apt_upgrade/01_Source_Code/Other_Files/datasets/policy/) — V2 (40 categories), V3 (50 categories), V4 (60 categories), plus 4 invalid V3 fixtures.

---

## ⚙️ Environment Variables

Copy `.env.example` → `.env` (backend) and `frontend/.env.example` → `frontend/.env` (frontend). Full details are in [`Environment_Configuration.md`](Sudo_apt_upgrade/06_Setup_Instructions/Environment_Configuration.md).

| Scope | Key Variables | Purpose |
| --- | --- | --- |
| **Core Backend** | `DATABASE_URL`, `REDIS_URL`, `ORG_ID`, `ALLOWED_ORIGINS` | PostgreSQL (PostGIS + pgvector), Redis broker, tenant UUID, CORS origins |
| **Auth & Storage** | `SUPABASE_URL`, `STORAGE_SERVICE_CREDENTIAL` | Supabase JWT/JWKS validation and private evidence bucket |
| **Frontend (`frontend/.env`)** | `VITE_SUPABASE_URL`, `VITE_SUPABASE_PUBLIC_KEY`, `VITE_API_URL` | Public browser auth and API origin (`http://localhost:8000`) |
| **AI & Retrieval (Optional)** | `AI_ENABLED`, `GEMINI_API_KEY`, `GEMINI_MODEL`, `EMBEDDING_MODEL`, `AUTO_ROUTE`, `AUTO_LINK`, `AUTO_RESOLUTION` | Gemini text/768-d embeddings and opt-in automation switches |
| **WhatsApp (Optional)** | `WHATSAPP_ENABLED`, `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, `TWILIO_WHATSAPP_FROM`, `WHATSAPP_WEBHOOK_URL` | Signed Twilio HTTPS webhook, interactive templates, and 24h replies |
| **Observability & Mail (Optional)** | `LANGFUSE_ENABLED`, `LANGFUSE_*`, `JUDGE_TRACE_URL`, `SMTP_*` | Sanitized Langfuse tracing and opt-in TLS email alerts |

---

## 🚀 Setup & Verification Instructions

### 1. Reconstruct the Standard Working Tree

From `Sudo_apt_upgrade/`, verify the SHA-256 manifest and restore the standard runtime layout into a fresh directory:

```bash
cd Sudo_apt_upgrade
python3 01_Source_Code/prepare.py ../civicai-demo
cd ../civicai-demo
```

### 2. Run the Automated Verification Suite (No External Credentials Needed)

Requires Docker Compose, Python 3.13/3.14, `uv`, Node 22.12+, `npm`, and Google Chrome (ports `6379`, `55439`, `15173`, `18111` free):

```bash
export COMPOSE_PROJECT_NAME=civicreplay
./infrastructure/check.sh
docker compose -f docker-compose.dev.yml --profile test stop
```

### 3. Run the Interactive Portal

1. Configure `.env` and `frontend/.env` following the [Installation Guide](Sudo_apt_upgrade/06_Setup_Instructions/Installation_Guide.md).
2. Run migrations (`alembic upgrade head`), import V1 (`python -m app.catalog import`), and initialize checkpoints (`python -m app.ai.graph`).
3. Start all services (Vite, FastAPI, Celery worker, Beat, outbox publisher, and Redis):

```bash
./infrastructure/dev.sh
```

4. Open **`http://localhost:5173`** (portal) and **`http://localhost:8000/docs`** (OpenAPI), then run `./infrastructure/smoke.sh` in another terminal.

---

## ✅ Verification Results, External Credentials & Limitations

On **31 December 2026**, the local check on revision `1b37f50` passed:
* **ESLint, TypeScript, Vite build, Ruff lint/format, and Alembic migrations (`001` → `014`)**
* **653 backend tests** (`pytest`, 1 opt-in live AI test skipped)
* **13 end-to-end browser tests** (Playwright + Chrome)

### Incomplete Features & External Credential Requirements
* **External Credentials Required for Live Mode:** Hosted Supabase Auth & Storage, Gemini API (text & embeddings), optional Groq/Whisper speech transcription, Twilio WhatsApp sender/webhook, SMTP email, and Langfuse tracing require external credentials not bundled in this repository.
* **Simulated vs. Live Verification:** Automated browser and Twilio tests use synthetic identities, local storage stand-ins, and simulated transport; live phone delivery, SMTP inbox delivery, and a public Langfuse trace URL require separate live configuration.
* **Demo Scope & Advisories:** Default work-order dispatch targets a local authenticated mock receiver. `npm` reported two moderate advisories during local installation that should be reviewed prior to any production deployment. This package is intended for synthetic evaluation; hosted deployment and production readiness remain unverified.
