# Six agents and their contracts

The official catalog activates a two-stage workflow. A specialist is a constrained software component. Six agents share the application and worker processes. They do not need six model subscriptions or independent servers.

```mermaid
flowchart LR
  UI[React citizen and staff views] --> API[FastAPI and Supabase JWT validation]
  API --> I[Intake graph]
  I --> D[(Versioned drafts)]
  D -->|owner confirms| G[(PostgreSQL and outbox)]
  G --> P[Publisher]
  P --> R[Redis]
  R --> W[Celery and LangGraph]
  W --> G
  W --> M[Loopback mock department]
  B[Celery Beat] --> W
  W -. sanitized measurements .-> L[Optional Langfuse]
```

```mermaid
flowchart TD
  I[Intake] -->|confirmed report| U[Recheck privacy and revision]
  U -->|routine| C[Case memory]
  U -->|protected| E[Action execution]
  C --> D[Duplicate intelligence]
  D --> P[Decision and policy]
  P --> F[Predictive intelligence]
  F --> A[Policy authorization]
  A --> E
  E -->|interrupt| H[Human review]
  H -->|versioned resume| E
  E -->|commit| O[History and outbox]
  S[Periodic scan] --> F2[Forecast and evaluate threshold]
  F2 -->|before deadline| N[Unique warning and dispatch]
```

| Specialist and backend module | Inputs and outputs | Permissions |
|---|---|---|
| Intake, `ai/intake.py` | Turn with report and answers to Draft with confidence, privacy flags, missing fields and question | Local Lingua detection, RapidFuzz matching and Presidio ID patterns. Optional masked classification on ambiguous opt-in text. Only the owner confirms the current revision. |
| Case memory, `ai/agents.py` | Context to ranked Evidence including official references, duration and outcomes | Read active screened history with pgvector cosine and PostgreSQL text rank. Suggest a cited approach without changing rules. |
| Duplicate intelligence | Context and policy to candidate IDs and scores | Read open PostGIS incidents, embeddings and assets. No writes. |
| Decision and policy | Evidence, intake, master and roster to Plan with route or review reason | Check policy, service area, urgency, affected count, risk and capacity. The model cannot choose SQL, officers or actions. |
| Predictive intelligence | Category, priority and load to Forecast | Read duration quartiles and SLA. The scheduled graph in `ai/monitor.py` adds an idempotent warning through domain functions. |
| Action execution | Versioned event and proposal to Outcome | Revalidate policy, role, capacity and incident in the transaction. Commit review, assignment or verified answer. Worker delivers committed side effects. |

## Policy and forecasting

`AI_ENABLED` controls background analysis. `AUTO_ROUTE` is separately off. Only routine LOW or MEDIUM cases with sufficient support, no outstanding reason and an eligible officer qualify. An urgency signal or 50 affected people prompts review. CRITICAL stays critical. A category fit score is a lexical heuristic. It is distinct from the similarity of a historical case. Neither is a calibrated probability.

Candidates share category, open status, compatible assets, radius (default 75 m) and a 30-day window. Ranking weights semantic match, distance, category and recency at 55/25/10/10 percent. `AUTO_LINK` defaults off. The opt-in rule additionally requires one match, identical nonempty asset, at least .90 cosine and .85 combined score, age up to three days, distance within a quarter radius and 15 m, and reported accuracy no worse than 15 m when known. The executor checks the shared officer, priority, policy version and taluka. Missing accuracy on a manual pin remains a risk. Validate thresholds locally before broader use.

`AUTO_RESOLUTION` and `INFORMATION_CATEGORIES` default to false and empty. A trusted operator must independently provision a matching `authorized_status_lookup` in `verified_answers`. A permitted master flag alone is insufficient. Only LOW priority original autonomous assignments without incidents or restrictions can qualify. A prior answer cannot be reused after a dispute. A successful lookup proposes RESOLVED. Citizen confirmation closes it. No real registry adapter is included.

The first and third quartiles of historical hours are multiplied by 1 + 0.5 × load. Fewer than five observations give insufficient data. The upper estimate crossing the SLA indicates high risk. Official deadlines use master days × 24 after assignment. Beat checks up to 50 pending cases per scan, default 60 seconds. Elapsed fraction of .8, high risk or load of .95 can trigger one level-zero warning per deadline. Breach and another day trigger levels one and two. Analytics counts three or more separate incidents per category in a rounded 0.01° cell over 30 days. The map suppresses counts below five. Capacity indicators are current snapshots.

## Persistence and security

Alembic 002 adds versioned snapshots, drafts, trace IDs, policy evidence, receipt and verified-answer storage. Migration 003 records simulated notification channels. The existing PostgresSaver checkpoints and leased outbox carry pause, retry and resume boundaries. An assigned incident shares work and a due date while preserving per-citizen tracking, history, feedback and disputes.

Restricted cases require cleared staff. Identity hiding additionally removes raw text, asset, exact location, files, notes and audit data from staff views. Staff may need a separate safe clarification channel. Do not use real personal data. The filters cannot guarantee recognition of all names, dialects or indirect identifiers. Treat stored drafts, checkpoints, history and embeddings as confidential.

## Post-implementation verification

The classes share a trust boundary and a database role. They run three LangGraph workflows. Intake is a compiled two-node graph with versioned turns in PostgreSQL. The post-confirmation graph uses durable checkpoints and human interrupts. Monitoring is a scheduled graph with persisted deadlines and unique warning records. Only the middle graph has a PostgresSaver. Decision and prediction are deterministic specialists. Model responses provide data and cannot submit action names. Tool access is limited by orchestration and transaction checks. There is no per-agent database sandbox.

### Current handoffs

1. Intake checks owner and version before optional calls. It screens the text and resolves service labels locally. For ambiguous text it can use a bounded cache of screened historical descriptions, then opted-in search over a complete active category vector index. Gemini or fallback can suggest a valid code if still uncertain. The score is label overlap with coverage and separation checks, or the measured vector similarity when it reaches `CATEGORY_THRESHOLD` (0.82) and leads the next category by `CATEGORY_MARGIN` (0.08). A provider answer carries the confidence the model gave itself, or 0 if the report tries to instruct the system. History suggestions and a category picked only by the citizen carry 0. For the official catalog, automatic assignment needs `AI_WEIGHT` (0.6) x this confidence + `HISTORY_WEIGHT` (0.4) x the share of the five most similar curated cases in the same category to reach `DECISION_THRESHOLD` (0.8). Missing cases count as disagreeing. Cases learned from citizens do not vote. Every other routing check still applies. HIGH, CRITICAL and protected categories go to a person whatever the score. Protected flags persist across edits. The portal shows the original text, impact and urgency before confirmation.
2. A confirmed draft with the same model and unchanged input can supply its query vector to case memory. The workflow validates vector dimensions, evidence fields, candidate distances and prediction shapes. Raw drafts are separate from checkpoint state. The official historical query requires active revision, category and matching department. Similarity below the configured history threshold needs lexical evidence to remain visible.
3. Duplicate intelligence ranks compatible incidents. Policy selects the active owner for a confident link. A candidate without a proposed link requires an explicit Modify decision. Approval rechecks fresh candidates. The executor serializes incident creation by organization and category and enforces the priority floor even after a human edit. Disputed reports increment input version and require review. An information lookup is eligible only for original LOW-priority assignments made autonomously with an allowlisted category, no shared work, and a matching trusted answer in the update snapshot.
4. The periodic graph compares the upper duration estimate to the whole assigned SLA. For a 32-hour upper estimate, 24-hour deadline and ten hours elapsed it reports 22 hours of estimated work, 14 SLA hours left and eight hours of potential overrun. Beyond the historical range it reports unknown remaining work. Warnings are unique per citizen deadline. Already warned cases are eligible for reassessment after five minutes. The department receives one event per incident, deadline, kind and escalation level.
5. Authorization, decision, receipt, AI_SYSTEM actor and delivery results are covered by local database tests. The installed Langfuse SDK exported a correlated workflow to memory. [External gates](KNOWN_ISSUES.md) remain.

### Delivery and operations

A notification task persists the event and the allowed localized channel previews in the same transaction. The template renderer receives a status code and language only. The administrator view aggregates provider attempts and failures from recorded routine worker usage over 24 hours. It excludes sensitive cases, interactive draft calls without a worker run and speech jobs without a grievance. No background health probe consumes provider quota. A configured, reviewed synthetic trace URL can be exposed to administrators. This does not publish or verify a remote trace.
