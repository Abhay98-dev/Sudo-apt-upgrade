"""Separate decision authors from UUIDs and expose the judge audit contract."""

from alembic import op

revision = "012"
down_revision = "011"


def upgrade():
    # Keep the original UUIDs and append-only evidence. Old missing scores stay NULL.
    op.execute("""
    ALTER TABLE audit_logs DROP COLUMN actor_type;
    ALTER TABLE audit_logs ADD COLUMN actor_type text GENERATED ALWAYS AS (
      CASE
        WHEN actor IS NOT NULL OR details->>'review' IS NOT NULL AND event LIKE 'workflow.%' AND event <> 'workflow.failure' THEN 'HUMAN'
        WHEN event LIKE 'operator.%' OR event IN ('operator_role_change','policy.updated') THEN 'ADMIN'
        WHEN details->>'actor'='AI_SYSTEM'
          OR (event IN ('workflow.assigned','workflow.review','workflow.resolution_proposed','workflow.clarification')
              AND details->>'actor' IS NULL) THEN 'AI_SYSTEM'
        ELSE 'SYSTEM'
      END) STORED;
    CREATE VIEW decision_audit WITH (security_invoker=true) AS
      SELECT id, org, target, event, actor_type AS actor, actor_type,
        CASE WHEN actor_type='AI_SYSTEM' THEN details->>'model' END AS model,
        CASE WHEN actor_type='AI_SYSTEM' AND jsonb_typeof(details->'confidence')='number'
          THEN (details->>'confidence')::double precision END AS confidence,
        created AS timestamp, created,
        coalesce(details->>'reasoning', details->>'reason') AS reasoning,
        details
      FROM audit_logs;
    REVOKE ALL ON decision_audit FROM PUBLIC;
    """)


def downgrade():
    op.execute("""
    DROP VIEW decision_audit;
    ALTER TABLE audit_logs DROP COLUMN actor_type;
    ALTER TABLE audit_logs ADD COLUMN actor_type text generated always as
      (case when actor is null then 'AI_SYSTEM' else 'HUMAN' end) stored;
    """)
