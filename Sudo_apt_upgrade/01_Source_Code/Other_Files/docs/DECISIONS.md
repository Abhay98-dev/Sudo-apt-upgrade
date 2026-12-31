> The [six-agent report](ENGINEERING_REPORT.md) and [official setup](DEMO_GUIDE.md) supersede overlapping legacy instructions and earlier test results below. See [agent contracts and policy](MULTI_AGENT_ARCHITECTURE.md).

# CivicAI decisions
1. The checklist defers deployment and consolidates the eight blueprint milestones into six local gates. Use that sequence. GitHub publication, cloud changes and provider approvals remain separate team decisions.
2. Use one Python application with separate API, worker, Beat and publisher processes. PostgreSQL owns the transaction. Redis loss delays automation while registration and manual operations remain available.
3. One report per citizen submission. Physical incidents share assignments and progress. Manual review controls linking until evaluated. Restricted cases remain individual.
4. Hosted Supabase is the integration target. Disposable PostgreSQL with PostGIS and pgvector supports tests without cloud credentials. No production auth bypass. Only synthetic development inputs.
5. AI is opt-in. Only validated routines with active policy can auto-route. Reviewed decisions must survive restarts and pass authorization again. Optional enhancements follow the core gates.
