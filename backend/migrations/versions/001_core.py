from pathlib import Path

from alembic import op

revision = "001"
down_revision = None


def upgrade():
    op.get_bind().exec_driver_sql(Path(__file__).with_suffix(".sql").read_text())


def downgrade():
    for table in reversed(TABLES.split()):
        op.execute(f"DROP TABLE civic.{table}")


TABLES = "organizations users organization_memberships departments officer_profiles policy_rules sla_rules incidents grievances grievance_locations attachments assignments status_history audit_logs human_reviews outbox_events ai_runs processed_actions idempotency_keys notifications escalations feedback historical_cases historical_case_embeddings incident_embeddings policy_chunks"
