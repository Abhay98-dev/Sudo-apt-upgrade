"""Bound reuse of embedding and verification evidence to the version it describes."""

from alembic import op

revision = "004"
down_revision = "003"


def upgrade():
    op.execute("""
    CREATE TABLE category_embeddings(
        org uuid,revision text,code text,model text,embedding vector(768) NOT NULL,
        PRIMARY KEY(org,revision,code,model),
        FOREIGN KEY(org,revision,code) REFERENCES master);
    ALTER TABLE drafts ADD COLUMN embedding vector(768), ADD COLUMN embedding_model text;
    ALTER TABLE verified_answers ADD COLUMN input_version int NOT NULL DEFAULT 1;
    ALTER TABLE outbox_events ADD COLUMN dispatch_key text;
    CREATE UNIQUE INDEX departmental_once ON outbox_events(org,dispatch_key) WHERE dispatch_key IS NOT NULL;
    CREATE INDEX current_history ON precedents(org,revision,category,case_id);
    CREATE INDEX case_audit ON audit_logs(org,target,id DESC);
    CREATE INDEX pending_review ON human_reviews(org,created) WHERE decision IS NULL;
    CREATE INDEX pending_warnings ON grievances(scanned NULLS FIRST,due) WHERE status in ('ASSIGNED','IN_PROGRESS');
    CREATE INDEX assigned_load ON assignments(org,officer) WHERE ended IS NULL;
    """)


def downgrade():
    op.execute("""
    DROP INDEX assigned_load,pending_warnings,pending_review,case_audit,current_history,departmental_once;
    ALTER TABLE outbox_events DROP COLUMN dispatch_key;
    ALTER TABLE verified_answers DROP COLUMN input_version;
    ALTER TABLE drafts DROP COLUMN embedding, DROP COLUMN embedding_model;
    DROP TABLE category_embeddings;
    """)
