"""Keep revocable, locally learned examples separate from the official import."""

from alembic import op

revision = "006"
down_revision = "005"


def upgrade():
    op.execute("""
    ALTER TABLE feedback ADD COLUMN resolution_version int;
    CREATE TABLE learned_cases(
        org uuid, gid uuid, revision text NOT NULL, category text NOT NULL,
        ref uuid NOT NULL DEFAULT gen_random_uuid(), closure_version int NOT NULL,
        event uuid NOT NULL UNIQUE REFERENCES outbox_events(id),
        state text NOT NULL CHECK (state IN ('queued','ready','withdrawn','failed')),
        model text NOT NULL, description text, outcome text, hours float CHECK(hours>0),
        embedding vector(768), updated timestamptz NOT NULL DEFAULT now(),
        PRIMARY KEY(org,gid), UNIQUE(org,ref),
        FOREIGN KEY(org,gid) REFERENCES grievances,
        FOREIGN KEY(org,revision,category) REFERENCES master,
        CHECK(CASE WHEN state='ready' THEN
            description IS NOT NULL AND outcome IS NOT NULL AND hours IS NOT NULL AND embedding IS NOT NULL
          ELSE description IS NULL AND outcome IS NULL AND hours IS NULL AND embedding IS NULL END)
    );
    CREATE INDEX learned_search ON learned_cases(org,revision,category,model) WHERE state='ready';
    """)


def downgrade():
    op.execute("DROP TABLE learned_cases; ALTER TABLE feedback DROP COLUMN resolution_version")
