# CivicAI portal review

The UI changes cover Citizen, Officer, Reviewer and Admin. The existing React routes, FastAPI contracts, authorization checks, assignment policy and database schema are unchanged. English, Hindi and Marathi are available from the header. Citizen descriptions, historical outcomes, notification bodies and other server-authored content retain the supplied wording.

## Role and route map

All API paths below are relative to `/api/v1`. The portal in `frontend/src/main.tsx` uses Supabase Auth for sign-in and reads the current membership from `GET /me`. The email in the header comes from the signed-in session. Navigation is role-specific. FastAPI remains responsible for access checks.

| Audience | Route and component | Calls and next step |
| --- | --- | --- |
| All roles | `/` · Queue | `GET /grievances/me?status=&offset=` and `GET /catalog`. Start a report, open an assignment, review a case or manage the roster. |
| All roles | `/case/:id` · CaseView, ReportBody, Timeline, Actions | `GET /grievances/{id}`, `GET /catalog`, `GET /uploads/{id}` for private evidence. Allowed changes use `POST /grievances/{id}/actions` with the case version. |
| All roles | `/notifications` · InboxPage, Preferences | `GET /notifications`, `POST /notifications/{event}/read`, `GET /preferences` and `POST /preferences?email=`. The bell shares the first page. Back returns to the inbox. |
| Citizen | `/new` · Intake | Read the catalog, then `POST /drafts` and `POST /drafts/{id}/confirm`. Local policy mode retains `POST /grievances`. An ordinary unfinished report can stay on the device after `POST /drafts/screen` allows it, and a lost request is retried with the same key. The receipt is shown as soon as the server confirms registration. |
| Citizen and officer | Intake and resolution evidence | `POST /uploads/sign`, `PUT /uploads/{id}` and authorized `GET /uploads/{id}`. Audio transcription still requires consent. |
| Officer | `/` · Queue, RiskCheck, Start | The roster comes from `/me`. Check risk reads visible open cases sequentially. Start reads the current version and submits the existing start action. Resolve opens case details to collect the required note and optional photo. |
| Reviewer | `/reviews` · Reviews | `GET /reviews?offset=` and `GET /reviews?gid=`. Decisions use `POST /reviews/{id}/decision`. A queued decision can take time to complete. |
| Reviewer and admin | Case assignments | `GET /departments` and `GET /grievances/{id}/candidates?category=` for permitted assignment controls. Reviewer team load uses the visible roster. |
| Admin | `/admin` · Admin, Overview, Categories, Roster | `GET /analytics/overview?category=`, `GET /departments`, `GET /deliveries`, `POST /admin/officers`. Official policy versions are read-only. Only deployments using local policies retain `POST /admin/policies`. |

## Understanding the numbers

- **Department names.** The original seed in `backend/app/seed.py` uses Sanitation. The official directory calls D003 Sanitation Department. The importer retains versioned rules. Analytics joins each case to its recorded rule version and groups by the exact department string. A historical row can have zero available capacity when no available routine officer has that exact name on their roster. Merging the two names in the UI could misstate actual workload.
- **Different totals.** The status chart covers routine reports in all workflow states. Department reports count only assigned and in-progress cases with a matching policy version. Jobs count distinct incidents or individual cases. Capacity sums available routine officer capacity. A resolved case can therefore appear in the chart and contribute zero current jobs. See `backend/app/modules/operations.py`.
- **Deadlines and search.** The SLA list uses hours from the medium-priority rule. The radius in metres is the distance used to find nearby possible duplicates, via PostGIS in `backend/app/modules/routing.py`. A value of 75 means 75 metres.
- **Forecasts.** The monitor can refresh an estimate after assignment. Completed reports omit the forecast. For active reports the staff view shows the last estimate, with synthetic provenance when indicated. The queue response lacks an aggregate risk count. Check risk requests current details only on demand.
- **Scope.** Queue counts and sorting describe the current filtered page of up to 25 reports. Admin case totals come from analytics. Mean resolution time weights the rounded resolved and closed status averages by report count. AI failures count provider attempts across routine cases over the last 24 hours, including retries. The category selection affects case metrics, not provider-wide activity.

## Data gaps for a separate API review

1. **Citizen response minimization.** The server projection in `backend/app/modules/cases.py` includes incident ID, processing status and the estimate object, which can include officer load. The UI hides these fields from citizens. They remain accessible in the network response. Removing them at the API boundary requires separate approval and contract tests.
2. **People and assignments.** The registry has officer IDs and workload, without display names or a list of unrostered accounts. Search and edit use the existing roster. New enrollment still needs an exact account ID. The citizen response omits officer information, and case detail does not reliably expose the department at assignment for every role. The UI uses available policy, review or roster data.
3. **History and language.** There is no route for fetching an individual precedent. Links target evidence on the same page when supplied. Officer-only reference IDs without evidence remain shortened. Staff can use the detected intake language. A citizen sometimes receives only the submission language hint, which can differ from the language typed.
4. **Aggregates.** Global per-role totals, exact assignment counts independent of workflow status, and risk counts without detail reads would need additional server data. Reviewer unassigned totals use pre-assignment workflow states. The current official department code translations correspond to the supplied public CSV and should be reviewed when replacing that catalog.

## Verification

See [Testing](TESTING.md) for isolated database setup. The test fixture clears a disposable database. Never run it against a deployment database. With those environment variables in place, run `pytest -q ../tests/e2e/test_browser.py` from backend and `npm run lint` and `npm run build` from frontend. No extra runtime libraries or credentials are required for the UI changes.

The browser test covers four signed-in roles, geography and voice controls, case decisions, status progression, Marathi service correction, one simulated 503, hidden citizen diagnostics, category lookup, language switching, roster capacity validation and Escape dismissal. The separate visual comparison uses local synthetic identities, the official catalog and synthetic cases. Actual citizen data and live model calls are excluded. Screen-reader testing, real device testing and live private media delivery remain separate verification tasks.

### Recorded checks on 29 December 2026

- Frontend ESLint, TypeScript and the Vite production build passed. The extended four-role Chrome test passed in 38.70 seconds. Ruff checked the changed test using the backend configuration.
- Desktop and mobile snapshots cover 16 baseline views at 1440 and 390 CSS pixels. The revised set also covers three new admin tab views, the roster drawer and seven Marathi examples. Full-page captures may be taller than the test viewport. Synthetic fixtures use the same case IDs at both stages. Times reflect the separate runs.
- The visual check visited 19 views at each width, switched to Hindi and Marathi and measured the document width for all three languages. All 114 combinations fit. Axe-core 4.10.3 reported no violations in 38 English scans using the WCAG 2.0 and 2.1 A and AA tags. This is not a WCAG certification. The drawer was tested separately for capacity validation, keyboard dismissal and successful saving in the test database.
- The prior backend suite result was 86 passed and one skipped live-provider check. This UI pass did not modify the backend or rerun that suite. The browser used isolated services. No production deployment or live provider verification was performed.
