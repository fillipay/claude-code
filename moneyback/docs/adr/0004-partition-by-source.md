# ADR-0004: Partition property_records by source_code, LOGGED staging tables

Status: accepted · Date: 2026-12-07 · Amends blueprint ADR-4

A state can have several sources (CA main file + Estates file in Phase 2). Partitioning by state
would make one source's swap wipe the other's records. `property_records` is `LIST`-partitioned by
`source_code`; matches are keyed by `(profile_id, source_code, source_property_id)`.

Staging tables are created LOGGED (the blueprint said UNLOGGED). An UNLOGGED table attached as a
partition is truncated after a crash and is not replicated, so a Multi-AZ failover would empty that
state's records. Staging tables carry `CHECK (source_code = 'X')` so ATTACH skips the validation
scan. The swap (detach → rename → attach) runs in one transaction with `lock_timeout = 30s`.
