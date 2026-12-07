"""account tombstones: stop pre-deletion sessions from re-creating a deleted account

Revision ID: 0002
Revises: 0001
"""

from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Minimal fraud/consistency record kept after purge (documented in the privacy policy):
    # an HMAC of the auth subject, when deletion was requested, and whether the one free full
    # claim had been used. No name, email or other profile data.
    op.execute(
        """
        CREATE TABLE account_tombstones (
          sub_ref TEXT PRIMARY KEY,
          deleted_at TIMESTAMPTZ NOT NULL DEFAULT now(),
          free_full_claim_used BOOLEAN NOT NULL DEFAULT false
        )
        """
    )


def downgrade() -> None:
    op.execute("DROP TABLE account_tombstones")
