from alembic import context

from app.core.database import connect, settings

with connect(settings.migration_database_url or settings.database_url).begin() as conn:
    conn.exec_driver_sql("CREATE SCHEMA IF NOT EXISTS civic")
    context.configure(connection=conn, version_table_schema="civic")
    context.run_migrations()
