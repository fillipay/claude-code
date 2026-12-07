# Runbook: ingestion, review and rollback

1. A run lands as `swapped`, `needs_review` or `failed` (see `GET /v1/admin/runs`).
2. `failed` + `checks.schema_drift`: compare the file header with the adapter's `ColumnContract`.
   Update the adapter (and its fixture + contract test) only after confirming the new layout with the source.
3. `needs_review` (row count ±20% or value ±25% vs last swapped run): inspect `validation_report`
   (deltas, reject reasons, masked samples). If legitimate (e.g. CA's June load), approve:
   `POST /v1/admin/runs/{id}/approve {"reason": "..."}` → swap + rematch are triggered.
4. Bad data went live: `POST /v1/admin/runs/{id}/rollback {"reason": "..."}` restores `_prev`
   (kept 7 days). Then trigger a support rescan if users were notified about wrong matches.
5. Local: `make ingest SOURCE=CA_SCO FILE=path/to/file.csv`.
