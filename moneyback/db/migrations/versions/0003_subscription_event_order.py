"""subscriptions.last_event_created: apply Stripe subscription events in order

Revision ID: 0003
Revises: 0002
"""

from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE subscriptions ADD COLUMN last_event_created BIGINT")


def downgrade() -> None:
    op.execute("ALTER TABLE subscriptions DROP COLUMN last_event_created")
