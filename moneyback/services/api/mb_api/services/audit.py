from __future__ import annotations

import uuid
from typing import Any

from mb_core.db.models import AuditLog
from sqlalchemy.orm import Session


def audit(
    db: Session,
    actor: uuid.UUID | None,
    role: str | None,
    action: str,
    target_type: str | None = None,
    target_id: str | None = None,
    metadata: dict[str, Any] | None = None,
    ip_hash: str | None = None,
) -> None:
    """Append-only (DB trigger). Metadata must hold IDs/enums only, never P1 content."""
    db.add(
        AuditLog(
            actor_user_id=actor,
            actor_role=role,
            action=action,
            target_type=target_type,
            target_id=target_id,
            metadata_=metadata,
            ip_hash=ip_hash,
        )
    )
