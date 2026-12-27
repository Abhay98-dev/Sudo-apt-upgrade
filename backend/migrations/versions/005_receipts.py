"""Make receiver persistence depend on its outbox event. Preserve legacy orphan rows."""

from alembic import op

revision = "005"
down_revision = "004"


def upgrade():
    op.execute(
        "ALTER TABLE mock_receipts ADD CONSTRAINT receipt_event FOREIGN KEY(id) REFERENCES outbox_events(id) NOT VALID"
    )


def downgrade():
    op.execute("ALTER TABLE mock_receipts DROP CONSTRAINT receipt_event")
