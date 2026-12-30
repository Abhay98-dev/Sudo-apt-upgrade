"""Twilio WhatsApp sessions and inbound message deduplication."""

from alembic import op

revision = "010"
down_revision = "009"


def upgrade():
    op.execute("""
    CREATE TABLE civic.whatsapp_sessions (
        org uuid NOT NULL REFERENCES civic.organizations(id),
        wa_id text NOT NULL,
        uid uuid NOT NULL,
        state text NOT NULL DEFAULT 'IDLE'
            CHECK (state IN ('IDLE', 'COLLECTING', 'AWAITING_CONFIRM')),
        active_draft_id uuid,
        active_draft_version int NOT NULL DEFAULT 0,
        pending_location jsonb,
        pending_attachments jsonb NOT NULL DEFAULT '[]'::jsonb,
        pending_transcript boolean NOT NULL DEFAULT false,
        last_inbound_at timestamptz NOT NULL DEFAULT now(),
        updated timestamptz NOT NULL DEFAULT now(),
        PRIMARY KEY (org, wa_id),
        FOREIGN KEY (org, uid) REFERENCES civic.organization_memberships(org, uid)
    );
    CREATE INDEX whatsapp_sessions_uid ON civic.whatsapp_sessions(org, uid);
    CREATE TABLE civic.whatsapp_processed_messages (
        message_sid text PRIMARY KEY,
        created timestamptz NOT NULL DEFAULT now()
    );
    """)


def downgrade():
    op.execute("""
    DROP TABLE IF EXISTS civic.whatsapp_processed_messages;
    DROP TABLE IF EXISTS civic.whatsapp_sessions;
    """)
