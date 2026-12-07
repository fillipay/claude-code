from __future__ import annotations

import os

from alembic import context
from sqlalchemy import create_engine


def _url() -> str:
    url = os.environ.get("DATABASE_URL", "postgresql+psycopg://mb:mb@localhost:5432/moneyback")
    return (
        url.replace("postgresql://", "postgresql+psycopg://", 1) if url.startswith("postgresql://") else url
    )


def run_migrations_online() -> None:
    engine = create_engine(_url())
    with engine.connect() as conn:
        context.configure(connection=conn, transactional_ddl=True)
        with context.begin_transaction():
            context.run_migrations()


run_migrations_online()
