"""baseline schema (BLUEPRINT §8 + review amendments)

Revision ID: 0001
Revises:
"""
from pathlib import Path

from alembic import op

from mb_core.db.partitions import create_partition_sql

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

INITIAL_SOURCES = ("CA_SCO", "NY_OSC", "TX_CPA")


def upgrade() -> None:
    sql = (Path(__file__).with_suffix(".sql")).read_text()
    op.get_bind().exec_driver_sql(sql)
    for code in INITIAL_SOURCES:
        op.execute(create_partition_sql(code))


def downgrade() -> None:
    op.execute("DROP SCHEMA public CASCADE; CREATE SCHEMA public;")
