"""Partition helpers for property_records (ADR-0004: LIST partitions by source_code).

Used by Alembic migrations AND the ingestion swap. Identifiers are validated against a
strict pattern before being interpolated into DDL.
"""

from __future__ import annotations

import re

_SOURCE_RE = re.compile(r"^[A-Z]{2}_[A-Z0-9]{2,16}$")


def partition_name(source_code: str) -> str:
    if not _SOURCE_RE.match(source_code):
        raise ValueError(f"invalid source code: {source_code!r}")
    return f"property_records_{source_code.lower()}"


def staging_name(source_code: str) -> str:
    return f"{partition_name(source_code)}_staging"


def prev_name(source_code: str) -> str:
    return f"{partition_name(source_code)}_prev"


def create_partition_sql(source_code: str) -> str:
    name = partition_name(source_code)
    return f"CREATE TABLE IF NOT EXISTS {name} PARTITION OF property_records FOR VALUES IN ('{source_code}')"


def create_staging_sql(source_code: str) -> list[str]:
    """A LOGGED staging table shaped like the parent, with the partition CHECK so ATTACH
    skips the full validation scan (review finding #3: never attach UNLOGGED tables)."""
    st = staging_name(source_code)
    return [
        f"DROP TABLE IF EXISTS {st}",
        f"CREATE TABLE {st} (LIKE property_records INCLUDING DEFAULTS INCLUDING CONSTRAINTS)",
        f"ALTER TABLE {st} ADD CONSTRAINT {st}_src_chk CHECK (source_code = '{source_code}')",
    ]


def staging_index_sql(source_code: str) -> list[str]:
    st = staging_name(source_code)
    return [
        f"ALTER TABLE {st} ADD PRIMARY KEY (source_code, id)",
        f"CREATE UNIQUE INDEX ON {st} (source_code, source_property_id)",
        f"CREATE INDEX ON {st} (state, last_norm, first_initial)",
        f"CREATE INDEX ON {st} (state, last_phonetic, first_initial)",
        f"CREATE INDEX ON {st} (state, business_norm) WHERE owner_type = 'business'",
        f"CREATE INDEX ON {st} USING gin (last_norm gin_trgm_ops)",
        f"CREATE INDEX ON {st} USING gin (business_norm gin_trgm_ops) WHERE owner_type = 'business'",
        f"ANALYZE {st}",
    ]


def swap_sql(source_code: str, *, has_current: bool) -> list[str]:
    """Run inside ONE transaction: current → _prev, staging → current."""
    cur = partition_name(source_code)
    prev = prev_name(source_code)
    st = staging_name(source_code)
    stmts = [f"DROP TABLE IF EXISTS {prev}"]
    if has_current:
        stmts += [
            f"ALTER TABLE property_records DETACH PARTITION {cur}",
            f"ALTER TABLE {cur} RENAME TO {prev}",
        ]
    stmts += [
        f"ALTER TABLE {st} RENAME TO {cur}",
        f"ALTER TABLE property_records ATTACH PARTITION {cur} FOR VALUES IN ('{source_code}')",
    ]
    return stmts


def rollback_sql(source_code: str) -> list[str]:
    cur = partition_name(source_code)
    prev = prev_name(source_code)
    return [
        f"ALTER TABLE property_records DETACH PARTITION {cur}",
        f"DROP TABLE {cur}",
        f"ALTER TABLE {prev} RENAME TO {cur}",
        f"ALTER TABLE property_records ATTACH PARTITION {cur} FOR VALUES IN ('{source_code}')",
    ]
