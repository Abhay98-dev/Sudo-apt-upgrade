# PostgreSQL

The initial revision is backend/migrations/versions/001_core.sql. Alembic owns the civic schema revision. The LangGraph library owns checkpoint tables in that schema and initializes them separately. Keep civic out of exposed Supabase API schemas. The search path includes extensions and public. Restrict CREATE there to trusted operators.

Use `uv run alembic upgrade head` from backend. For a split-role setup initialize LangGraph with the schema owner once, then grant application privileges with a reviewed version of infrastructure/grants.sql. Configure the runtime account separately. Run app.manage only as the operator. Database grants and storage policies require verification for each project.

Organization plus subject identifies a membership. Department names are tenant keys. Versioned policy categories and derived priority SLA rows avoid maintaining separate mutable category definitions. A grievance may point to an incident. An active assignment references exactly one individual grievance or shared incident. Partial unique indexes prevent duplicate active assignments. Incident members have synchronized work status and deadline. Individual closure and feedback stay independent.

Locations are geography points with longitude first. GiST supports incident distance filtering. The exact cosine lookup uses the configured embedding space, category and tenant. No approximate index has been justified by the dataset size.

## Rebuild a disposable environment

Use an empty dedicated civic_test database. The integration harness clears civic.organizations and dependent records between fixtures. Never point it at shared data. Rollback of revision 001 drops application tables and data. It leaves extensions and separately managed checkpoints in place. Exercise rollback only in an empty disposable instance. Back up before schema changes and restore to a separate database for recovery tests.
