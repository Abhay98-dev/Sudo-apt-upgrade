"""WhatsApp chat sessions and the inbound message ids already handled."""

from alembic import op

revision = "011"
down_revision = "010"


def upgrade():
    op.execute("""
    CREATE TABLE whatsapp_sessions (
        org uuid NOT NULL REFERENCES organizations,
        wa_id text NOT NULL CHECK(length(wa_id) BETWEEN 3 AND 160),
        uid uuid NOT NULL,
        state text NOT NULL DEFAULT 'IDLE'
            CHECK(state IN ('IDLE','COLLECTING','AWAITING_CONFIRM')),
        language text NOT NULL DEFAULT 'en' CHECK(language IN ('en','hi','mr')),
        language_fixed boolean NOT NULL DEFAULT false,
        active_draft_id uuid,
        active_draft_version int NOT NULL DEFAULT 0,
        picked_category text,
        picked_taluka text,
        pending_location jsonb,
        pending_attachments jsonb NOT NULL DEFAULT '[]'
            CHECK(jsonb_typeof(pending_attachments)='array'),
        pending_transcript boolean NOT NULL DEFAULT false,
        pending_action jsonb,
        focus_gid uuid,
        voice_consent_at timestamptz,
        opted_out boolean NOT NULL DEFAULT false,
        last_inbound_at timestamptz NOT NULL DEFAULT now(),
        updated timestamptz NOT NULL DEFAULT now(),
        PRIMARY KEY(org,wa_id),
        FOREIGN KEY(org,uid) REFERENCES organization_memberships);
    CREATE INDEX whatsapp_sessions_user ON whatsapp_sessions(org,uid);

    CREATE TABLE whatsapp_processed_messages (
        message_sid text PRIMARY KEY CHECK(length(message_sid) BETWEEN 1 AND 64),
        claimed timestamptz NOT NULL DEFAULT now(),
        attempts int NOT NULL DEFAULT 1,
        done boolean NOT NULL DEFAULT false,
        created timestamptz NOT NULL DEFAULT now());
    CREATE INDEX whatsapp_processed_created ON whatsapp_processed_messages(created);
    """)


def downgrade():
    op.execute("""
    DROP TABLE whatsapp_processed_messages;
    DROP TABLE whatsapp_sessions;
    """)
