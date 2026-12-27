# CivicAI post-implementation engineering audit

**26 December 2026 · Local demonstration supported. HackFusion compliance remains partial.** Hosted trace access, real model and speech performance, and deployment controls remain unverified. This report supersedes the initial [engineering report](ENGINEERING_REPORT.md). The assessment covers the working tree based on 2e795cb, including the previously uncommitted implementation. No external deployment, shared-database migration, real message or public trace was performed.

## Scope and evidence

The review compared the supplied master instructions, HackFusion problem statement and MultiAgents reference against the actual routes, workers, graphs, migrations, frontend and tests. Verification used a separate Compose project, PostgreSQL with PostGIS and pgvector, Redis, headless Chrome, signed synthetic JWTs, deterministic AI adapters and a real HTTP loopback receiver. The continuation inspected the saved test artifacts and reused the completed runs. No paid model calls or new live vector generation were needed.

- [Requirement matrix](PS_COMPLIANCE_MATRIX.md) covers the problem statement, master sections and demonstration evidence.
- [Architecture and contracts](MULTI_AGENT_ARCHITECTURE.md) gives the two diagrams, tool permissions and policy behavior.
- [Testing](TESTING.md), [performance](PERFORMANCE.md) and [security](SECURITY.md) describe methodology, results and limitations.
- [Deployment and live checks](DEPLOYMENT.md) gives the exact manual setup, rollout and verification steps. [Demo guide](DEMO_GUIDE.md) covers accounts, roles and replay.

## Findings and remediation

Severity describes the potential effect of the previous implementation. A passing regression demonstrates only its tested scope.

| Priority | Root cause and consequence | Change and evidence |
|---|---|---|
| P0 | Token subset similarity could treat a one-word fragment as a complete classification. Contradictory locations and population impact could be lost. | Added token coverage, a margin between candidates, explicit conflict checks, local multilingual phrases, declared impact extraction and an enforced priority floor. test_adaptive_intake checks human downgrades and ambiguous text. |
| P0 | A stale or foreign draft could consume provider resources before owner checks. Changing service could erase prior privacy signals. | Check owner and revision before optional processing, retain restricted flags and suppress external processing of flagged cases. Protected edit, C030, multilingual and cable tests passed. |
| P0 | A disputed case could qualify again with an earlier trusted answer. A human-approved route could inadvertently trigger autonomous resolution. | Increment input version on dispute. Only initial automatic LOW assignments can use the protected lookup. Recheck source, category, policy and input version in the mutation. test_stale_answer and test_verified_information passed. No independent live registry exists. |
| P0 | Approval could ignore competing incidents. Shared progress could emit repeated departmental events per citizen. | Explicit duplicate choice, fresh checks inside the category lock, shared officer and taluka checks, evidence revalidation and a unique dispatch key. test_shared_lifecycle, test_ambiguous_approval and test_racing_drafts_and_workers passed. |
| P0 | Worker execution depended on partial lease checks. Role changes and stale decisions could race with writes. | Bind the write to the stored live payload and scope. Recheck membership and the active review under locks. Role CLI serializes changes. Revocation, stale policy, lease recovery and assignment under a restricted database role passed. |
| P1 | The receiver lacked a database relationship to its event. Old receipts survived fixture resets. A replay test observed nine receipts instead of one. | Added receipt_event FK and replay and content checks. Repeated requests create one receipt. Zero orphans and successful explicit validation were observed on the disposable database. |
| P1 | Semantic category search was absent and the catalog label matcher abstained on most text. An embedding could be repeated after confirmation. | Added a screened revision-scoped example cache, opt-in category vector lookup and model-specific vector reuse. Fixture test proves 30 label vectors plus one query, no second query and no text generation for a confident retrieval. |
| P1 | The forecast did not expose remaining work versus time left or distinguish a shared job from its reports in department workload. | Added pinned-SLA comparisons, explicit overrun and remaining ranges, workload, overdue and risk aggregates. Replayed warnings, two-report job counts and 32-hour versus 24-hour arithmetic passed. |
| P1 | Quota cooldown was local to a process. Repeated retries could amplify external failures. | Added shared Redis budgets, expiring concurrency leases, bounded jitter and cooldown. Tested concurrent permit denial, malformed outputs, timeouts, fallback and 429. No global daily token ledger. |
| P1 | Notification simulation recorded labels without useful channel content. The default launcher could leave authenticated mock delivery disabled. | Added localized, fixed email and WhatsApp previews. Protected reports receive no external preview. The launcher exports a temporary backend token when unset. Real loopback and localized preview tests passed. Combined launcher received shell syntax checks only. |
| P1 | A mocked trace adapter did not prove SDK interoperability. Sharing a real trace could expose private data. | Verified the installed SDK against a local exporter. A synthetic email was absent and spans shared a correlation ID. Only a reviewed same-authority URL can appear in admin. No live share is claimed. |
| P2 | Stale performance values, an absent final report and overlapping legacy instructions could mislead operators. | Corrected the final measurement table, linked the current evidence, added read-only preflight and separated development from production instructions. |
| P3 | Portions of the UI still use English and have limited accessibility coverage. | Localized key draft actions and templates, clarified duplicate handling and showed status evidence. Formal accessibility and native-language evaluation remain open. |

## Six-agent assessment

There are **six functional specialists coordinated by three graphs**. Intake persists editable turns and requires citizen confirmation. Case Memory retrieves cited history. Duplicate Intelligence filters open incidents. Policy and Decision selects a permitted route or review. Predictive Intelligence estimates delays and independently rechecks deadlines. Action Execution invokes versioned domain operations and commits outbox work. The post-confirmation graph pauses and resumes through PostgresSaver. Review rejection returns a case to human handling. Forecasting, routing, dispatch and template rendering do not need a generative model.

The reference architecture is substantially implemented at the application layer. The components share process privileges. Some nested evidence remains dictionary-based and the process boundary offers no independent sandbox for each agent. Speech is consent-based. There is no separate hosted translation adapter. Historical suggestions are advisory. Live multilingual semantic matching and threshold precision require independent evaluation.

## Change inventory

| Area | Important paths |
|---|---|
| Agent execution | backend/app/ai/{intake,classification,agents,graph,monitor,providers,budget,telemetry,evaluate_catalog}.py |
| Access and state | backend/app/modules/{cases,common,priority,registry,routing,reviews,schemas,api}.py, backend/app/manage.py |
| Operations and delivery | backend/app/modules/{dispatch,operations,sla,mail,templates}.py, backend/app/workers/jobs.py |
| Data and setup | backend/app/{catalog,preflight}.py, backend/app/core/config.py, backend/alembic.ini, infrastructure/{dev.sh,check.sh,grants.sql}, .env.example |
| Screens | frontend/src/pages/{Intake,Cases,Admin}.tsx, frontend/src/services/api.ts, frontend/src/i18n.ts |
| Evidence | backend/tests/test_agents.py, tests/e2e/{test_browser,demo}.py, tests/load/audit.py, contracts/openapi.json and docs |

Migration 004 adds category and reusable draft vectors, input binding, unique dispatch keys and query indexes. Migration 005 protects receipt lineage. The single head is 005. The local QA catalog reported 30 categories and 422 screened historical cases eligible for indexing. Outside fixture tests the inspected model space held zero category and zero history vectors. Counts on the user's deployment are unknown. No live database has been altered. Review the [migration ledger](DATABASE.md) before rollout.

## Results

| Verification | Result |
|---|---|
| Initial independent baseline | 47 backend passes, one live skip, one browser pass |
| Last full backend suite | 63 passed, zero failed, one opt-in live test skipped in 20.45 s |
| Earlier agent selection | 23 passed, already represented in later coverage |
| Browser | Four-role scenario passed in 12.20 s, then 11.66 s after the final UI work |
| Targeted continuation | 10 passed in 5.36 s, then three overlapping checks passed in 2.37 s after Alembic configuration and local constraint validation |
| Static and build | Ruff lint and format checks on 57 Python files. ESLint and TypeScript passed. Vite built in 6.12 s with a dependency annotation warning. |
| Synthetic load | 192 burst and 480 paced authenticated requests completed with zero observed errors. Paced p95 draft 184.46 ms, confirmation 146.62 ms, detail 111.33 ms, direct graph task 104.71 ms. Burst draft p95 was 686.54 ms. |
| CPU and memory | Paced run used 13.57 process CPU seconds over 59.62 seconds, 282,008 KiB peak combined RSS, 1,969,080 Redis bytes at sample. Four database connections were observed at sample. |
| Offline diagnostic | 667 correct suggestions, 133 abstentions, zero incorrect suggestions. All 127 protected descriptions flagged and 17 routine cases flagged. Templates overlap even after removing exact copies. |
| Video | 126 frames at one frame per second, 126 seconds. Browser captures and observed local results from separate synthetic tests. Produced before the final preview and administrative changes. |

The test selections overlap. The two new continuation tests were run directly. No new full-suite total is inferred. The load harness submits actual API requests in process and calls the task directly with fixture vectors. It measures neither hosted throughput nor sustained Celery broker capacity. The C004 test counted one fixture query embedding and zero text calls. The protected fixture forbade embedding. No real token use, cost, speech accuracy or hosted success was measured.

## Decision and remaining gates

| Area | Assessment |
|---|---|
| HackFusion | PARTIAL. Local execution is demonstrable. The mandatory public trace and hosted quality evidence are outstanding. |
| Multi-agent implementation | Substantial local evidence for all six roles, shared execution and recovery. Independent privilege isolation and full provider observability remain incomplete. |
| Security and reliability | Scoped tests passed. Screening cannot guarantee anonymity. A short local exercise cannot establish reliability under VM loss or hosted outages. |
| Local demo | Ready for synthetic replay. Normal interactive use still needs a configured development database, Supabase login and roster. |
| Hosted deployment | Unverified. Needs deployment-specific network, TLS, account, grants, storage and recovery tests. |
| Production | Not ready. Requires approved data handling, independent accuracy assessment, trusted source integration, geographic validation, monitoring, retention and disaster recovery. |

At handoff the local environment contained nonempty database, Redis, Supabase, storage, Gemini, fallback and speech settings. Text AI and fallback were enabled in the original file. Their validity was not tested. Langfuse credentials and host, the public share URL, persistent mock token and SMTP service were absent. The frontend uses the localhost API default. A separate migration URL is optional for a development owner account. Live verification must occur on an approved synthetic project. See [deployment](DEPLOYMENT.md) and [open issues](KNOWN_ISSUES.md) for exact steps and remaining limitations.
