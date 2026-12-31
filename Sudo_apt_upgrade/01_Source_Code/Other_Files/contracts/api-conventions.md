# REST v1

Requests under /api/v1 carry Authorization Bearer access tokens. Actor, tenant and trusted roles are server derived. IDs are UUIDs except tracking references (GRV-year-12 hexadecimal characters). Timestamps carry a UTC offset. Queue, review and notification pages use a zero-based offset and 25 items. History pages contain 50 items. The contract snapshot is openapi.json. Regenerate from backend with `uv run python -m app.contracts`.

Submission requires an Idempotency-Key of 8 to 120 characters. Reuse the same key only for identical input. A repeated submission returns the same ID with current state. Updates carry a case version. Decisions use the review version. Conflicts return 409. Invalid requests return 422. The error shape is shown below.

```json
{"error":{"status":401,"message":"Invalid or expired session","request_id":"30000000-0000-4000-8000-000000000010"}}
```

Roles are citizen, officer, reviewer and admin. Ordinary progress starts at SUBMITTED and passes through TRIAGE, ASSIGNED, IN_PROGRESS, RESOLVED and CLOSED. Additional states are UNDER_REVIEW, AWAITING_CLARIFICATION and REOPENED. Processing status tracks QUEUED, RUNNING, WAITING_FOR_INPUT, WAITING_FOR_REVIEW, SUCCEEDED, RETRYING, FAILED or MANUAL_REQUIRED separately.

Up to four JPEG, PNG or Opus WebM/Ogg objects per submission. Each is at most 8,000,000 bytes. Raw upload tickets expire after five minutes. Storage reads are signed for 60 seconds.
