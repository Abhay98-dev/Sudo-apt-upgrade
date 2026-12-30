# API guide

See [wire conventions](../contracts/api-conventions.md) and [OpenAPI](../contracts/openapi.json). The client is frontend/src/services/api.ts. All routes below use /api/v1 except health.

| Operation | Endpoint |
| --- | --- |
| Liveness, database and broker | GET /health/live and /health/ready |
| Membership | GET /me |
| Reserve, verify and read evidence | POST /uploads/sign, PUT /uploads/{id}, GET /uploads/{id} |
| Intake and queue | POST /grievances, GET /grievances/me |
| Tracking | GET /grievances/{id}, /timeline and /candidates?category=ROADS under that resource |
| Changes | POST /grievances/{id}/actions with action and version |
| Shared work | GET /incidents and /incidents/{id} |
| Review | GET /reviews, POST /reviews/{id}/decision |
| Routing configuration | GET /departments, POST /admin/policies and /admin/officers |
| Aggregates | GET /analytics/overview |
| Inbox | GET /notifications, POST /notifications/{event}/read |
| Email opt-in | GET /preferences and POST /preferences?email=true |

Example synthetic request

```bash
curl -f http://localhost:8000/api/v1/grievances \
 -H "Authorization: Bearer $CIVIC_TOKEN" -H 'Content-Type: application/json' \
 -H 'Idempotency-Key: synthetic-sample-001' \
 -d '{"text":"Road surface broken near synthetic market","language_hint":"en"}'
```

The receipt contains id, tracking_id, status, processing_status and version. The actor-scoped queue works for all four roles. The action names and fields are in the Action schema. Assignment requires a route with category, officer, priority and policy_version. A shared incident may be selected by its UUID. Resolution requires a note. Review decisions require a reason in comment. Modification supplies an entire replacement route.

## Official catalog additions
Authenticated GET /api/v1/catalog returns service codes, labels, protection indicators and talukas. Citizens POST /api/v1/drafts with report, category, taluka, affected and optional allow_ai. For edits send draft_id and version. POST /api/v1/drafts/{id}/confirm requires the current version and confirmed=true. Only the owner can confirm. POST /api/v1/drafts/screen takes report and category, stores nothing and returns private and unsure, so the form knows whether it may keep a copy on the device. Replaying confirmation returns the same grievance. The legacy direct submission route rejects new requests when the master is active.

GET /api/v1/deliveries returns up to 50 scoped routine departmental events for administrators and reviewers. POST /mock-api/work-orders requires the configured internal bearer token, an outbox event UUID as Idempotency-Key and the matching delivery payload. The versioned OpenAPI snapshot documents request schemas.

When an earlier draft was hidden solely because the service was missing, the owner's case detail can include a `service_correction` with a code and title. After checking the proposed service and consenting to normal handling, the citizen can POST `{"action":"confirm_service","version":3,"service_code":"C007"}` to the case actions endpoint. Use the returned version and code. The server rechecks the draft and pending review, records the correction, supersedes the pending review and queues fresh analysis on the same case. A reviewer decision or stale version blocks the change. Assignment still depends on the usual policy checks.

The administrator-only analytics overview includes catalog counts, job and department summaries, provider_activity for routine worker attempts during the previous 24 hours, and a nullable judge_trace. Provider counts are historical observations. A missing row is not a successful health check. Routine notification responses may include simulated email_subject, email_body and whatsapp_body. Older records can have only a template code. Protected notifications omit channel previews.
