> The [six-agent report](ENGINEERING_REPORT.md) and [official setup](DEMO_GUIDE.md) supersede overlapping legacy instructions and earlier test results below. See [agent contracts and policy](MULTI_AGENT_ARCHITECTURE.md).

# Process and data boundaries

The React portal obtains an access token from Supabase Auth. FastAPI validates it, retrieves the scoped membership and dispatches to domain services. The configured tenant is server-owned. The API uses synchronous SQLAlchemy sessions and bounded thread dispatch. Each engine allows four pooled connections and two overflow connections per process. The API limits concurrent request handling to 16. Each running graph also holds a separate checkpoint connection.

Registration locks a scoped idempotency key and commits the grievance, timeline, audit, key and outbox in one transaction. A publisher scans due rows using SKIP LOCKED. Redis delivers IDs to Celery. Workers claim an expiring lease in PostgreSQL. The publisher also reconciles expired work. The assignment or review transaction records its processed action. Notification delivery uses a recipient/event unique constraint. A single Beat schedules deadline scans each minute.

The manual route and graph share assignment, eligibility, incident, transition and history services. Review decisions are distinct from assignment. Administrative policy changes create versions. The executor checks the latest version and officer capacity under locks. Only the assigned officer can certify resolution.

The database and private evidence bucket require backup. Redis can be repopulated from pending events. The active case and queues refresh every ten seconds. Notifications refresh every 17 seconds, department and candidate lists every 31 seconds, and profile and catalog every minute. A database pool timeout emits a `database_pool_timeout` log with the route template, request ID and checked-out connection count. The dashboard retries a failed 503 read once after a short delay. Writes are never automatically replayed by the browser. The web client clears private query data when the authenticated identity changes.
