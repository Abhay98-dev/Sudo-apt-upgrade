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
