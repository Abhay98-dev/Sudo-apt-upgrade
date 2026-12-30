"""Versioned live policy snapshots. Existing catalogs are V1."""

from alembic import op

revision = "007"
down_revision = "006"


def upgrade():
    op.execute("""
    ALTER TABLE catalogs ADD COLUMN generation int NOT NULL DEFAULT 1 CHECK(generation BETWEEN 1 AND 4);
    CREATE UNIQUE INDEX policy_generation ON catalogs(org,generation) WHERE generation>1;
    ALTER TABLE grievances ADD COLUMN policy_answers jsonb NOT NULL DEFAULT '{}',
        ADD COLUMN effective_department text, ADD COLUMN policy_pending boolean NOT NULL DEFAULT false;
    CREATE TABLE policy_changes(
        org uuid, gid uuid, revision text, prior_due timestamptz, due timestamptz,
        prior_officer uuid, department text NOT NULL, missing jsonb NOT NULL, created timestamptz default now(),
        PRIMARY KEY(org,gid,revision), FOREIGN KEY(org,gid) REFERENCES grievances,
        FOREIGN KEY(org,revision) REFERENCES catalogs);
    """)


def downgrade():
    op.execute("""
    DROP TABLE policy_changes;
    ALTER TABLE grievances DROP COLUMN policy_answers, DROP COLUMN effective_department, DROP COLUMN policy_pending;
    ALTER TABLE catalogs DROP COLUMN generation;
    """)
