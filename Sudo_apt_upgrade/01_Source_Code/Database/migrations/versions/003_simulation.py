"""Private synthetic notification receipts."""

from alembic import op

revision = "003"
down_revision = "002"


def upgrade():
    op.execute("alter table notifications add column simulated jsonb")


def downgrade():
    op.execute("alter table notifications drop column simulated")
