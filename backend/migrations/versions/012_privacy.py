"""Consent ledger and citizen privacy requests (Digital Personal Data Protection Act, 2023)."""

from alembic import op

revision = "012"
down_revision = "011"


def upgrade():
    op.execute("""
    CREATE TABLE consent_events (
        id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
        org uuid NOT NULL REFERENCES organizations,
        uid uuid NOT NULL,
        purpose text NOT NULL CHECK(purpose IN
            ('email_updates','ai_processing','voice_transcription','whatsapp_updates')),
        granted boolean NOT NULL,
        language text NOT NULL DEFAULT 'en' CHECK(language IN ('en','hi','mr')),
        source text NOT NULL DEFAULT 'web' CHECK(source IN ('web','whatsapp')),
        reference uuid,
        created timestamptz NOT NULL DEFAULT now(),
        FOREIGN KEY(org,uid) REFERENCES organization_memberships);
    CREATE INDEX consent_events_user ON consent_events(org,uid,purpose,id DESC);

    CREATE TABLE privacy_requests (
        org uuid NOT NULL REFERENCES organizations,
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        uid uuid NOT NULL,
        kind text NOT NULL CHECK(kind IN ('erasure','correction')),
        status text NOT NULL DEFAULT 'OPEN' CHECK(status IN ('OPEN','DONE','REFUSED')),
        note text NOT NULL DEFAULT '' CHECK(length(note) <= 500),
        reply text NOT NULL DEFAULT '' CHECK(length(reply) <= 500),
        created timestamptz NOT NULL DEFAULT now(),
        resolved timestamptz,
        decided_by uuid,
        FOREIGN KEY(org,uid) REFERENCES organization_memberships);
    CREATE UNIQUE INDEX privacy_requests_open ON privacy_requests(org,uid,kind)
        WHERE status='OPEN';
    CREATE INDEX privacy_requests_queue ON privacy_requests(org,status,created);
    """)


def downgrade():
    op.execute("""
    DROP TABLE privacy_requests;
    DROP TABLE consent_events;
    """)
