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
        if (
            "011" in versions
            and not conn.exec_driver_sql("SELECT to_regclass('civic.grievance_tasks')").scalar()
        ):
            raise CommandError(
                "This early 011 schema lacks 010 linked tasks. Reconcile on a copy before upgrading. See docs/JUDGING.md."
            )
    context.configure(connection=conn, version_table_schema="civic")
    context.run_migrations()
