"""Structured JSON logging with a field allowlist (§16.2 P3: no PII in logs)."""

from __future__ import annotations

import json
import logging
from typing import Any

ALLOWED_FIELDS: frozenset[str] = frozenset(
    {
        "event",
        "route",
        "method",
        "status_code",
        "duration_ms",
        "trace_id",
        "request_id",
        "user_ref",
        "job_id",
        "scan_id",
        "run_id",
        "source_code",
        "state",
        "count",
        "rows",
        "matcher_version",
        "task",
        "error_type",
        "template",
        "tier",
        "result",
    }
)


class AllowlistJsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        out: dict[str, Any] = {"level": record.levelname, "logger": record.name, "msg": record.getMessage()}
        extra = getattr(record, "fields", None)
        if isinstance(extra, dict):
            for k, v in extra.items():
                if k in ALLOWED_FIELDS:
                    out[k] = v
                else:
                    out.setdefault("dropped_fields", []).append(k)
        return json.dumps(out, default=str)


def configure_logging(level: int = logging.INFO) -> None:
    handler = logging.StreamHandler()
    handler.setFormatter(AllowlistJsonFormatter())
    root = logging.getLogger()
    root.handlers[:] = [handler]
    root.setLevel(level)


def log(logger: logging.Logger, msg: str, **fields: Any) -> None:
    logger.info(msg, extra={"fields": fields})
