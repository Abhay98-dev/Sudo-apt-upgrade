# Deployment handoff

Development only. No VM, public DNS, Vercel project, production data or cloud deployment was provisioned.

1. Confirm ARM64 availability, service eligibility, limits, backups and incident ownership. Build backend/Dockerfile from backend for linux/arm64. Test Python 3.13 wheels, run dependency and container scans, and pin validated digests.
2. Build the portal from frontend with npm ci and npm run build. Configure only the public project URL, public key and HTTPS API origin. Serve dist with history fallback. Set CSP, frame and referrer restrictions at the hosting edge.
3. On a future private Oracle network run Caddy, API, worker, publisher, exactly one Beat and persistent authenticated Redis with AOF and noeviction. Use one application image with the commands from infrastructure/dev.sh and a writable Beat schedule under /tmp. Restrict inbound access to HTTPS, certificate validation and administrator-only SSH. Development Compose is unsuitable for public exposure.
4. Isolate credentials per process. Require TLS to Supabase, verify connection options, apply reviewed database and storage grants, migrate once and confirm checkpoint access. Test private upload and denied reads from a different user.
5. Monitor queue age, worker failures, SMTP outcomes, provider cooldowns, deadline scans, API latency, database pool pressure, disk and Redis persistence. Measure hosted limits separately. The single VM is a failure domain.
6. Test restoration of database and objects to a separate environment. For rollback stop publishers and workers, restore compatible image digests, verify schema compatibility and drain pending events. Prefer forward fixes. Do not drop tables to roll back a live release.

A production Compose stack, remote monitoring and release tag remain gated on the local and hosted validation records in TESTING.md.
