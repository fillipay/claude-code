"""Partition helpers for property_records. Implementation lives in mb_core.db.partitions
so the ingestion workers can share it; this module is the path CLAUDE.md documents."""

from mb_core.db.partitions import (  # noqa: F401
    create_partition_sql,
    create_staging_sql,
    partition_name,
    prev_name,
    rollback_sql,
    staging_index_sql,
    staging_name,
    swap_sql,
)
