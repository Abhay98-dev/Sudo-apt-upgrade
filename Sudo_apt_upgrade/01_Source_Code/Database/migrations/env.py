from alembic import context
from alembic.util import CommandError

from app.core.database import connect, settings

with connect(settings.migration_database_url or settings.database_url).begin() as conn:
    conn.exec_driver_sql("CREATE SCHEMA IF NOT EXISTS civic")
    if conn.exec_driver_sql("SELECT to_regclass('civic.alembic_version')").scalar():
        versions = set(
            conn.exec_driver_sql("SELECT version_num FROM civic.alembic_version").scalars()
        )
        if "workflows" in versions:
            raise CommandError(
                "Experimental workflows schema detected. Preserve it and follow docs/JUDGING.md for an isolated V1 rehearsal. Do not stamp the database."
            )
        # Early builds of the field verification branch used 011 and 012 for other tables.
        if versions & {"011", "012"} and not conn.exec_driver_sql(
            """SELECT to_regclass('civic.grievance_tasks') IS NOT NULL
            AND to_regclass('civic.whatsapp_sessions') IS NOT NULL
            AND to_regclass('civic.evidence_checks') IS NULL"""
        ).scalar():
            raise CommandError(
                "This 011 or 012 schema came from an early branch and does not match the current migrations. Recreate a disposable database or reconcile on a copy before upgrading. See docs/JUDGING.md."
            )
    context.configure(connection=conn, version_table_schema="civic")
    context.run_migrations()
