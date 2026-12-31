[civicai_readme.md](https://github.com/user-attachments/files/37041546/civicai_readme.md)
<div align="center">

# 🏛️ CivicAI · HackFusion 4.0

**Multilingual, Agentic Civic Grievance Redressal via Web Portal & WhatsApp**

[![Python](https://img.shields.io/badge/Python-3.13%20%7C%203.14-3776AB?style=for-the-badge&logo=python&logoColor=white)](Sudo_apt_upgrade/01_Source_Code/Backend/pyproject.toml)
[![FastAPI](https://img.shields.io/badge/FastAPI-009688?style=for-the-badge&logo=fastapi&logoColor=white)](Sudo_apt_upgrade/01_Source_Code/Backend/app/main.py)
[![React](https://img.shields.io/badge/React_19-20232A?style=for-the-badge&logo=react&logoColor=61DAFB)](Sudo_apt_upgrade/01_Source_Code/Frontend/package.json)
[![TypeScript](https://img.shields.io/badge/TypeScript-3178C6?style=for-the-badge&logo=typescript&logoColor=white)](Sudo_apt_upgrade/01_Source_Code/Frontend/tsconfig.json)
[![PostgreSQL](https://img.shields.io/badge/PostgreSQL_17-PostGIS_%7C_pgvector-4169E1?style=for-the-badge&logo=postgresql&logoColor=white)](Sudo_apt_upgrade/01_Source_Code/Database/)
[![LangGraph](https://img.shields.io/badge/LangGraph-Multi--Agent-1C3C3C?style=for-the-badge)](Sudo_apt_upgrade/01_Source_Code/Backend/app/ai/graph.py)
[![Celery](https://img.shields.io/badge/Celery_%2B_Redis-Async_Queue-37814A?style=for-the-badge&logo=celery&logoColor=white)](Sudo_apt_upgrade/01_Source_Code/Backend/app/workers/jobs.py)
[![Twilio](https://img.shields.io/badge/WhatsApp-Twilio-25D366?style=for-the-badge&logo=whatsapp&logoColor=white)](Sudo_apt_upgrade/01_Source_Code/Backend/app/modules/whatsapp_twilio.py)

<p>
  <a href="Sudo_apt_upgrade/02_Documentation/Project_Overview.pdf">📄 Project Overview</a> ·
  <a href="Sudo_apt_upgrade/02_Documentation/Architecture_Diagram.png">🏗️ Architecture</a> ·
  <a href="Sudo_apt_upgrade/03_Demo/Screenshots/README.md">🖼️ 19 Demo Screens</a> ·
  <a href="Sudo_apt_upgrade/04_Test_Cases/Test_Cases.pdf">🧪 Test Cases</a> ·
  <a href="Sudo_apt_upgrade/06_Setup_Instructions/Installation_Guide.md">⚙️ Setup Guide</a> ·
  <a href="Sudo_apt_upgrade/05_Presentation/Project_Presentation.pptx">📊 Presentation</a>
</p>

<br />

![CivicAI Operations Dashboard](Sudo_apt_upgrade/03_Demo/Screenshots/17-admin-operations.png)

</div>

---

## ✨ Overview

**CivicAI** helps residents report civic problems **through the web portal or WhatsApp** and follow them through repair, field verification, and dispute resolution.

A single report about a burst water pipe can automatically coordinate work across three departments: the **water** and **electrical** teams start immediately, the **road crew** waits until the pipe repair is complete, and the citizen keeps **one unified tracking reference** (`GRV-...`).

- 🌐 **Multilingual Intake:** Supports English, Hindi, Marathi, and Latin-script (Hinglish/Marathi) phrases via text, map pins, photos, and optional voice.
- 🤖 **6-Agent Decision Pipeline:** Combines LangGraph checkpoints, `pgvector` similarity, PostGIS proximity, and deterministic policy rules.
- 🛡️ **Human-in-the-Loop & Privacy First:** Protects sensitive/identity-hidden cases, blocks prompt-injection attempts, and includes a DPDP-aligned consent & data privacy portal.
- 🔄 **Resilient Async Execution:** Transactional PostgreSQL outbox, Redis broker, Celery workers with expiring leases, and Celery Beat SLA/reminder scans.

---

## 🔄 How a Report Moves Through CivicAI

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

1. **Intake & Confirmation:** Residents describe an issue in English, Hindi, or Marathi (including supported Latin-script phrases). The portal accepts text, a confirmed map pin, photos, and optional voice; WhatsApp collects the same details with interactive buttons/lists or text fallback. Citizens review and confirm before registration.
2. **Background Processing:** PostgreSQL commits the grievance and its outbox event atomically. A publisher dispatches due events to Redis, and Celery workers process analysis, notifications, and follow-ups asynchronously with leases and processed-action idempotency.
3. **Evidence-Backed Decision:** Six collaborating software agents evaluate the report—retrieving screened history, checking nearby open incidents, enforcing active policy rules and officer capacity, forecasting SLA risk, and executing or pausing for human review.
4. **Human Control:** Eligible routine reports can auto-assign when enabled. Missing evidence, ambiguous duplicates, or protected content route to cleared human reviewers. Every decision is logged in `decision_audit`, distinguishing `HUMAN`, `ADMIN`, `SYSTEM`, and `AI_SYSTEM` actors.
5. **Feedback & Prevention:** Citizens confirm, rate, or dispute resolutions. High-rated closures can add privacy-screened advisory examples to Case Memory (withdrawn immediately if reopened). Repeated repairs at the same location surface preventive hotspot inspections.

> ### 💬 Try a WhatsApp Complaint
> Send **`Irregular water supply in Nanded for 3 days`** to the configured Twilio WhatsApp sender. Answer any follow-up questions, review the summary, and reply **`YES`**.
>
> Use **`status <GRV-REF>`** or **`my reports`** to track progress. See the [Environment Configuration Guide](Sudo_apt_upgrade/06_Setup_Instructions/Environment_Configuration.md) for signed HTTPS webhook setup, interactive templates, and plain-text fallback.

---

## 🤖 The Six-Agent Architecture

![CivicAI System Architecture](Sudo_apt_upgrade/02_Documentation/Architecture_Diagram.png)

| # | Agent | Responsibility | Implementation |
| :-: | :--- | :--- | :--- |
| **1** | **Intake** | Language & sensitivity detection, local/semantic classification, missing-field prompts, versioned drafts | [`ai/intake.py`](Sudo_apt_upgrade/01_Source_Code/Backend/app/ai/intake.py) |
| **2** | **Case Memory** | Ranks screened historical precedents (`pgvector` + full-text) and advisory citizen-confirmed closures | [`ai/agents.py`](Sudo_apt_upgrade/01_Source_Code/Backend/app/ai/agents.py) · [`ai/learning.py`](Sudo_apt_upgrade/01_Source_Code/Backend/app/ai/learning.py) |
| **3** | **Duplicate Intelligence** | Compares nearby open PostGIS incidents by distance, asset ID, recency, and semantic similarity | [`ai/agents.py`](Sudo_apt_upgrade/01_Source_Code/Backend/app/ai/agents.py) · [`modules/routing.py`](Sudo_apt_upgrade/01_Source_Code/Backend/app/modules/routing.py) |
| **4** | **Decision & Policy** | Enforces active catalog rules, taluka overrides, priority floors, clearance, and officer capacity | [`ai/agents.py`](Sudo_apt_upgrade/01_Source_Code/Backend/app/ai/agents.py) · [`modules/policy.py`](Sudo_apt_upgrade/01_Source_Code/Backend/app/modules/policy.py) |
| **5** | **Predictive Intelligence** | Estimates duration quartiles adjusted for officer load; triggers preventive SLA warnings | [`ai/monitor.py`](Sudo_apt_upgrade/01_Source_Code/Backend/app/ai/monitor.py) · [`modules/sla.py`](Sudo_apt_upgrade/01_Source_Code/Backend/app/modules/sla.py) |
| **6** | **Action Execution** | Revalidates state under DB locks, commits assignments/reviews/verified answers, and queues delivery | [`modules/reviews.py`](Sudo_apt_upgrade/01_Source_Code/Backend/app/modules/reviews.py) · [`modules/dispatch.py`](Sudo_apt_upgrade/01_Source_Code/Backend/app/modules/dispatch.py) |

---

## 👥 Role-Based Workspaces

| Role | Entry Points | Key Capabilities |
| :--- | :--- | :--- |
| **Citizen** | My Reports, Chat, New Report, WhatsApp | Draft & confirm reports, track timelines, answer clarifications, manage privacy/consent, rate, close, or dispute. |
| **Reviewer** | Work Queue, Reviews | Inspect AI proposals & evidence, approve/modify/clarify/reject, split cross-department tasks, approve/reject repair photos. |
| **Officer** | Work Queue, My Tasks | Start assigned work, respect task dependencies, upload repair evidence, resolve cases, review hotspot inspections. |
| **Administrator** | Administration, Live Policies | Monitor workload & SLA alerts, manage officer rosters & escalation tiers, activate V1–V4 policies, inspect deliveries. |

---

## 🧩 All Seven Extensions

| Extension | What It Demonstrates | Visual & Automated Evidence |
| :--- | :--- | :--- |
| **01 · Live Policy** | Upgrade Nanded `C001` from **V1 → V4** live. Preserves tracking ID and original age while updating owner, SLA, and required fields. Invalid snapshots fail safely. | [Policy Screen](Sudo_apt_upgrade/03_Demo/Screenshots/18-policy-preview.png) · [`test_policy_versions.py`](Sudo_apt_upgrade/01_Source_Code/Backend/tests/test_policy_versions.py) |
| **02 · Adversarial Input** | A water complaint asking for admin access stays a normal water case. Embedded instructions and unsafe retrieved history are logged (`instruction.ignored`) and never obeyed. | [`test_guard.py`](Sudo_apt_upgrade/01_Source_Code/Backend/tests/test_guard.py) · [`test_agents.py`](Sudo_apt_upgrade/01_Source_Code/Backend/tests/test_agents.py) |
| **03 · Cross-Department Work** | Linked task DAGs (road crew waits for water repair). Unchanged `A → B → A` transfer loops stop and escalate to a senior officer. Required tasks gate resolution. | [Transfer Loop](Sudo_apt_upgrade/03_Demo/Screenshots/09-transfer-loop.png) · [`test_tasks.py`](Sudo_apt_upgrade/01_Source_Code/Backend/tests/test_tasks.py) |
| **04 · Field Verification** | Pure-Pillow EXIF, perceptual dHash, crop, and sharpness checks flag reused/cropped repair photos for human review without accusing missing-EXIF uploads of fraud. | [Evidence Review](Sudo_apt_upgrade/03_Demo/Screenshots/11-evidence-review.png) · [`test_field_checks.py`](Sudo_apt_upgrade/01_Source_Code/Backend/tests/test_field_checks.py) |
| **05 · Connectivity & Silence** | Offline/lost-response retries register exactly one case via idempotency keys. Silent citizens receive reminders and reviewer flags—silence never auto-closes a case. | [`test_draft.py`](Sudo_apt_upgrade/01_Source_Code/Other_Files/tests/e2e/test_draft.py) · [`test_silence.py`](Sudo_apt_upgrade/01_Source_Code/Backend/tests/test_silence.py) |
| **06 · Recurring Hotspots** | Separates duplicate reports of one incident from repeated failures after repairs. Generates root-cause hypotheses with uncertainty notes for officer inspection review. | [Hotspot Screen](Sudo_apt_upgrade/03_Demo/Screenshots/19-hotspot-inspection.png) · [`test_person_c.py`](Sudo_apt_upgrade/01_Source_Code/Backend/tests/test_person_c.py) |
| **07 · Disputes & SLA Ladder** | Duty Officer → Supervisor → Senior Officer handoffs on disputes or missed deadlines. Preserves full `deadline_history` and flags missing coverage for human intervention. | [`test_ladder.py`](Sudo_apt_upgrade/01_Source_Code/Backend/tests/test_ladder.py) |

---

## 🛠️ Technology Stack & Datasets

| Layer | Technologies | Source |
| :--- | :--- | :--- |
| **Frontend** | React 19, TypeScript, Vite, Tailwind CSS, TanStack Query, React Hook Form + Zod, i18next, Leaflet, Recharts | [`Frontend/src/`](Sudo_apt_upgrade/01_Source_Code/Frontend/src/) |
| **Backend & Auth** | FastAPI, Pydantic, Uvicorn, Supabase Auth (JWT/JWKS), Supabase Storage, Structlog | [`Backend/app/`](Sudo_apt_upgrade/01_Source_Code/Backend/app/) |
| **AI & Retrieval** | LangGraph, Gemini (text & 768-d embeddings), optional Groq/Ollama fallback, Lingua, RapidFuzz, Presidio | [`Backend/app/ai/`](Sudo_apt_upgrade/01_Source_Code/Backend/app/ai/) |
| **Data & Queues** | PostgreSQL 17, PostGIS, pgvector, SQLAlchemy 2, Alembic (head `014`), Redis 7.4, Celery & Beat | [`Database/`](Sudo_apt_upgrade/01_Source_Code/Database/) · [`workers/jobs.py`](Sudo_apt_upgrade/01_Source_Code/Backend/app/workers/jobs.py) |
| **Delivery & Tracing** | Twilio WhatsApp (interactive templates + text fallback), optional SMTP, mock work-order receiver, Langfuse | [`modules/whatsapp_twilio.py`](Sudo_apt_upgrade/01_Source_Code/Backend/app/modules/whatsapp_twilio.py) · [`ai/telemetry.py`](Sudo_apt_upgrade/01_Source_Code/Backend/app/ai/telemetry.py) |

- **Official V1 Dataset** ([`datasets/official/`](Sudo_apt_upgrade/01_Source_Code/Other_Files/datasets/official/)): **30 categories**, **20 departments**, and **800 synthetic historical references**.
- **Live Policy Snapshots** ([`datasets/policy/`](Sudo_apt_upgrade/01_Source_Code/Other_Files/datasets/policy/)): **V2 (40 categories)**, **V3 (50 categories)**, **V4 (60 categories)**, plus 4 invalid V3 test fixtures.

---

## 🚀 Quick Start

### 1. Reconstruct the Standard Working Tree

From the `Sudo_apt_upgrade/` folder, verify the SHA-256 manifest and restore the standard runtime paths into a fresh directory:

```bash
cd Sudo_apt_upgrade
python3 01_Source_Code/prepare.py ../civicai-demo
cd ../civicai-demo
```

### 2. Run the Automated Verification Suite (No Provider Keys Needed)

Requires Docker Compose, Python 3.13/3.14, `uv`, Node 22.12+, `npm`, and Google Chrome (ports `6379`, `55439`, `15173`, `18111` free):

```bash
export COMPOSE_PROJECT_NAME=civicreplay
./infrastructure/check.sh
docker compose -f docker-compose.dev.yml --profile test stop
```

### 3. Run the Interactive Portal

1. Copy `.env.example` → `.env` and `frontend/.env.example` → `frontend/.env`, then configure Supabase and PostgreSQL (see [Installation Guide](Sudo_apt_upgrade/06_Setup_Instructions/Installation_Guide.md)).
2. Start all services (Vite, FastAPI, Celery worker, Beat, outbox publisher, and Redis):

```bash
./infrastructure/dev.sh
```

3. Open the portal at **`http://localhost:5173`** and API docs at **`http://localhost:8000/docs`**, then run `./infrastructure/smoke.sh` in another terminal.

---

## ✅ Verification & Known Limitations

On **31 December 2026**, the local verification suite on revision `1b37f50` passed:
- **ESLint, TypeScript, Vite production build, Ruff lint/format, and Alembic migrations (`001` → `014`)**
- **653 backend tests** (`pytest`, 1 opt-in live AI test skipped)
- **13 end-to-end browser tests** (Playwright + Chrome)

**Limitations:**
- Automated browser and Twilio tests use synthetic identities, local storage stand-ins, and simulated transport; live phone delivery, SMTP, hosted Supabase Auth, Gemini/speech quotas, and public Langfuse trace access require separate live configuration.
- `npm` reported two moderate advisories during local installation—review dependencies before any production deployment.
- This package is designed for synthetic evaluation; hosted deployment and production readiness remain unverified.

---

<div align="center">
  <a href="Sudo_apt_upgrade/06_Setup_Instructions/Requirements.txt">System Requirements</a> ·
  <a href="Sudo_apt_upgrade/06_Setup_Instructions/Environment_Configuration.md">Environment Variables</a> ·
  <a href="Sudo_apt_upgrade/01_Source_Code/Other_Files/docs/JUDGING.md">Operator Rehearsal</a> ·
  <a href="Sudo_apt_upgrade/02_Documentation/Submission_Checklist.md">Submission Checklist</a>
</div>
