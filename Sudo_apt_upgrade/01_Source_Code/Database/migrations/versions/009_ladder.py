"""Escalation ownership and immutable deadline transitions. 008 is reserved for C."""

from alembic import op

revision = "009"
down_revision = "007"


def upgrade():
    op.execute("""
    ALTER TABLE officer_profiles ADD COLUMN tier smallint NOT NULL DEFAULT 0 CHECK(tier BETWEEN 0 AND 2);
    ALTER TABLE grievances ADD COLUMN human_intervention_required boolean NOT NULL DEFAULT false,
        ADD COLUMN last_escalation_failure timestamptz;
    CREATE TABLE deadline_history (
        org uuid, gid uuid, trigger_key text, reason text NOT NULL, note text NOT NULL,
        prior_level int NOT NULL, level int NOT NULL, previous_owner uuid, owner uuid,
        prior_due timestamptz, due timestamptz, created timestamptz NOT NULL,
        intervention boolean NOT NULL, PRIMARY KEY(org,gid,trigger_key),
        FOREIGN KEY(org,gid) REFERENCES grievances);
    CREATE INDEX deadline_case ON deadline_history(org,gid,created);
    """)


def downgrade():
    op.execute("""
    DROP TABLE deadline_history;
    ALTER TABLE grievances DROP COLUMN human_intervention_required,DROP COLUMN last_escalation_failure;
    ALTER TABLE officer_profiles DROP COLUMN tier;
    """)
