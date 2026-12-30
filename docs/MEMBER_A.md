# Member A · live policy, escalation and chat

This guide covers the synthetic HackFusion district. Run the demo in an isolated development project. Activation changes every open case for the organization. The clock scan covers **all organizations** in its database. Keep real grievances and credentials out of this environment.

## Review order

| Local branch | Compare against | Scope |
| --- | --- | --- |
| `member-a/live-policy` | `main` | Ext 01, migration 007, policy data, API, Admin and citizen screens, offline comparison |
| `member-a/escalation` | `member-a/live-policy` | Ext 07, migration 009, roster, deadline history, B26 and demo clock |
| `member-a/chat-and-limits` | `member-a/escalation` | Citizen chat, tracking, translations, B24, browser scenario and handoff |

PR #7 uses the combined branch `memberA`, including the review fixes below. The three earlier branches are local checkpoints. Member B should review the routing and agent integration. Member C should review the notification, case and task interfaces. Run `./infrastructure/check.sh` on a clean test machine before merging. It starts Docker services on ports 55439 and 6379 and uses a disposable civic_test database.

The combined branch has one Alembic head at 009. Its chain is 006 → 007 → 009. Member C's 008 is absent here. If 008 lands first, make the **unmerged** 009 depend on it before rollout and test a fresh upgrade plus an upgrade from 006. If both migrations are already in use on separate branches, reconcile the heads with an Alembic merge revision. Never renumber a deployed revision.

## Prepare a demo

1. Follow [development setup](DEVELOPMENT_SETUP.md) and the [role guide](DEMO_GUIDE.md#role-walkthrough). Check the target database, take a restorable snapshot, and stop old application processes before schema changes. Keep external models, tracing, email and automatic resolution disabled for the offline demonstration.
2. Run these checks from the repository root. Use the operator's connection for catalog imports. The CLI reads DATABASE_URL. Alembic may use MIGRATION_DATABASE_URL separately.

```bash
cd backend
uv sync --frozen
uv run alembic heads
uv run alembic upgrade head
uv run python -m app.preflight --database
```

3. Only if the catalog is empty, install V1 from the three original files in datasets/official.

```bash
uv run python -m app.catalog validate
uv run python -m app.catalog import
uv run python -m app.preflight --database
```

4. With split roles, reapply [grants.sql](../infrastructure/grants.sql) after migrations and checkpoint setup. Return to the repository root and start `./infrastructure/dev.sh` with the appropriate development environment. Open http://localhost:5173. For containers, mount the repository's datasets directory read-only at /srv/datasets in the API and any catalog operator container. The backend image alone lacks these CSV files.
5. Use **Admin → Live policies** to see the active version and preview C001 in Nanded. Activation via the demo API requires a database role allowed to write the master tables. The restricted civic_app role cannot do this. Keep the runtime grants restricted and use the operator CLI below in that configuration. Refresh the portal after CLI activation.

## Ext 01 rehearsal

File a synthetic pothole report through Chat, choose C001 and Nanded, confirm, and save the GRV number. Keep that case open. Check the original creation date, active department, questions and deadline on the same reference after each activation.

| Version | Categories | Department | Base deadline from submission | Required fields | Escalation hours |
| --- | ---: | --- | --- | --- | --- |
| V1 | 30 | D001 | 5 days | None | 24 / 12 |
| V2 | 40 | D021 | 4 days | landmark | 24 / 12 |
| V3 | 50 | D021 | 2 days | landmark, access_blocked | 24 / 12 |
| V4 | 60 | D021 | 3 days | landmark, access_blocked, days_seen | 12 / 6 |

Use **Activate V2** or run the following in backend. Repeat the import once to check idempotency. Continue with V3 and V4 separately after inspecting each change.

```bash
uv run python -m app.catalog validate --root ../datasets/policy/V2
uv run python -m app.catalog import --root ../datasets/policy/V2
uv run python -m app.catalog import --root ../datasets/policy/V2
```

After V2 and before valid V3, test a bad snapshot in a temporary copy. The following validation should fail with row 9 and D999. V2 remains active. Other supplied replacements are duplicate_id (row 52), unknown_field (row 8) and unsafe_closure (row 18).

```bash
scratch=$(mktemp -d)
cp -R ../datasets/policy/V3 "$scratch/V3"
cp ../datasets/policy/invalid_V3/unknown_department.csv "$scratch/V3/grievance_category_master.csv"
uv run python -m app.catalog validate --root "$scratch/V3"
```

Each update reads only department_directory, grievance_category_master, fields and local_rules. An exact taluka override changes department and SLA and can add review. Protected and non-automatic services require a reviewer. New questions are validated again at activation. Reply on the case page. Valid answers survive. A changed route can require **Reviewer → Reviews → Modify** and an eligible officer for the new department. Urgent missing details trigger a reviewer notification. Changed assignments are retired before rerouting. Existing escalation timers continue while the revised base due date is recorded separately. Closed and resolved cases are left intact until disputed.

V1 owns the original 800 references. New snapshots retain the original department on historical evidence and reuse eligible existing history IDs. Protected references are excluded from active retrieval. Category embeddings are revision-specific. Activation spends no model quota, so the new revision may have zero category vectors. Check preflight before scheduling any optional paid indexing. Never import policy_cases.csv or treat it as complaint history.

## Ext 07 and B26 rehearsal

For an interactive demonstration register separate officer accounts and add them to the department roster. In **Admin → Live policies → Escalation roster**, choose duty, supervisor and senior levels. For C001 use Road Inspection Cell from V2 onward. Officers must be active, available, below capacity and appropriately cleared. An officer with active work cannot switch levels or departments.

For an isolated automation demo, the following creates deterministic database profiles at all three levels for each active department. It creates 60 profiles at V1 or 84 at V2–V4. Rerun after V2 if seeded earlier. These mock profiles have no Auth login or restricted clearance. Avoid mixing them with an interactive roster because the selector may choose a mock owner.

```bash
APP_ENV=demo uv run python -m app.member_demo officers
```

1. At V4 answer all C001 questions. Add the citizen's before photo from the case page if missing. Assign the duty officer, start work, then resolve with a work note and an after photo. Actual uploads require configured private storage. The automated scenario uses verified fixture rows.
2. As the citizen, dispute the resolution and give a reason. Open the same reference. The supervisor gets 12 hours. The former officer receives a generic message without a case link, subject to clearance. The officer loses case access.
3. In backend, run the first scan about 13 simulated hours after the dispute. Repeat it to check deduplication. Refresh the case and verify the senior officer has a six-hour window. Use the last scan to flag intervention.

```bash
APP_ENV=demo APP_TIME_OFFSET_SECONDS=46800 uv run python -m app.member_demo scan
APP_ENV=demo APP_TIME_OFFSET_SECONDS=46800 uv run python -m app.member_demo scan
APP_ENV=demo APP_TIME_OFFSET_SECONDS=72000 uv run python -m app.member_demo scan
```

The offsets are absolute relative to real time. They apply to the scan process only. Database writes persist. No wall clock is changed. Production configuration rejects a nonzero offset. A missing eligible owner also flags intervention. An escalation never supplies missing citizen answers or grants review approval. Inspect **Escalation history** for prior and current deadlines and the main timeline for the dispute.

### Escalation when staffing is incomplete

Migration 009 initializes existing officers at duty level. An escalation level records the history of the case, so it can differ from the tier of its current officer.

- **Missed deadline with no eligible successor** — the case advances one level up to level 2. The current officer keeps the incident, assignment and work status. Reviewers receive an intervention alert. At level 2 the prior deadline remains visible. Repeated scans skip flagged cases.
- **Dispute with no eligible successor** — a reviewer can open the reopened case in the work queue, choose the category and assign an available officer at any tier. Clearance, department and capacity still apply. The same override applies to reviewer decisions in Reviews. Automatic routing and administrators retain their tier checks.
- **Waiting for the citizen** — the policy deadline continues to run so outstanding details cannot hide overdue work. A handoff during clarification consumes one active assignment for the new officer and leaves the report waiting for input. A partial response keeps that slot unless new restrictions require releasing it. A further handoff transfers it. A complete answer releases the slot for the next routing decision. No field work can begin while clarification is outstanding.

To exercise the fallback, start with only a duty officer, resolve a report and dispute it as the citizen. Sign in as a reviewer and assign the reopened case to the duty officer. Verify the level remains 1 and the officer can start work. The browser scenario exercises this path. The backend tests also check deadlines at all three levels and workload during clarification.

## Chat and request limits

Open /chat as a citizen. Describe a problem, verify the service and taluka, answer the policy questions and confirm. Enter the GRV reference in a fresh chat to track it. Only the signed-in citizen's own reports are returned. The chat uses the existing draft and confirmation endpoints with optional AI draft analysis off. The configured workflow still runs after confirmation. Use the full form for map, voice and photo intake. Chat is guided and keeps UI state in memory. Server drafts follow existing retention rules.

Health endpoints bypass both request budgets. Normal API traffic has 600 requests per minute per client address and 16 concurrency slots per process. Opt-in draft analysis and consented upload tickets use AI_REQUEST_RPM (default 30) and four separate slots. Redis stores counters with a process-local fallback. These limits do not cap asynchronous provider spend. Configure trusted proxy handling before public access.

## Interfaces for B and C

- Use `app.modules.policy.for_case(master_row, grievance)` or `GET /api/v1/policies/{code}?taluka=Nanded`. Case detail returns policy fields and outstanding questions for the active revision. Use `report.policy_answers` during drafting or `POST /api/v1/grievances/{gid}/policy-answers` with the case version and an answers object. The standard Intake form remains B's integration. A citizen can also attach one verified missing before image via `POST /api/v1/grievances/{gid}/before-photo` with version and attachment UUID. Photo authenticity and linked tasks belong to C.
- Use `app.modules.ladder.now(session)` for reminders and `owner(session, org, department, level, restricted=False, exclude=None)` in a transaction for an eligible officer UUID or None. Pass the department name and level 0, 1 or 2. Owner selection locks the profile. Case detail includes deadlines and human_intervention_required.
- C replaces `app.modules.task_gate.has_open_required_tasks(session, org, gid)` when task storage lands. Today the stub returns false because this schema has no tasks. The closing path holds the case lock and rejects a true result. B's dedicated injection detection and C's escalation alerts panel are separate changes.

## Verification

Run the comparison from backend against the original supplied archive. It reads the examples in memory, independently computes expectations from the archive and checks the installed files' resolver. No database writes, embeddings or model calls are involved.

```bash
uv run python -m app.policy_check "$HOME/Downloads/HackFusion_Policy_Updates.zip"
```

| Version | New | Open | Require review | Missing or invalid | Overdue on 2026-12-29 |
| --- | ---: | ---: | ---: | ---: | ---: |
| V2 | 5,990 | 2,010 | 3,602 | 2,417 | 1,341 |
| V3 | 6,410 | 1,590 | 4,190 | 4,020 | 1,067 |
| V4 | 6,660 | 1,340 | 4,210 | 4,094 | 949 |

All 24,000 comparisons agreed on department, due date, review, protection, outstanding fields, evidence and escalation windows. Counts can overlap. This is a rule consistency check. There are no organizer-supplied outcome labels. It does not measure model accuracy or a 24,000-case database migration.

Regression coverage lives in backend/tests/test_policy.py, test_ladder.py, test_limits.py and tests/e2e/test_browser.py. Use the local civic_test environment in infrastructure/check.sh. Avoid running the test harness against shared data.

### Local verification on 30 December 2026

- The isolated PostgreSQL and Redis run used civic_test on port 55449 and Redis on 56389 to avoid interfering with the development stack. Alembic reported 009 as the sole head and current revision.
- The backend run passed 155 tests in 83.13 seconds. The opt-in live model test was skipped. The four-role browser scenario passed in 25.55 seconds, including admin activation of V2, mobile C009 submission through Chat and tracking by GRV reference. The last operator permission and queued dispatch checks were subsequently covered by the backend run.
- Ruff checks and formatting, the API contract, ESLint, the Vite production build and Git whitespace checks passed. These were individual checks with installed dependencies on alternate ports. The stock check.sh command was not run against the developer's usual ports.
- Hosted Auth, private storage, restricted runtime grants, live AI, Langfuse and hosted deployment remain unverified. No shared database was migrated. Key rotation remains an operator task. Policy activation is synchronous and rechecks open cases in one transaction. Measure lock time on a copy before using it on a busy database.

### PR #7 follow-up

The four new missing-successor checks reproduced three officer 404s and one reviewer 409 on 7ba1e96. After the fix the local backend suite passed 161 tests with the live provider test skipped. The expanded browser scenario passed twice, including reopening and reassignment through the reviewer screen. The earlier intermittent failure was not reproduced. Ruff, ESLint, TypeScript and the production build passed. Regenerating OpenAPI produced no diff. These results cover the Member A branch in isolation. Repeat the integration checks against the merged base before release.
