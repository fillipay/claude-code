"""Notification queue with dedupe, prefs and quiet hours (§13.4, R10)."""

from __future__ import annotations

import logging
import uuid
from datetime import UTC, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from mb_core.config import get_settings
from mb_core.db.models import Notification, NotificationPrefs, User
from mb_core.logging import log
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from mb_workers.notifications.providers import EmailProvider, get_email_provider
from mb_workers.notifications.templates import TEMPLATES, render

logger = logging.getLogger(__name__)

PREF_FOR_TEMPLATE = {
    "new_matches": "email_new_matches",
    "settlement_deadline": "email_deadlines",
    "claim_reminder": "email_deadlines",
    "monthly_digest": "email_marketing",
}
QUIET_START, QUIET_END = time(21, 0), time(8, 0)


def enqueue(
    s: Session,
    user_id: uuid.UUID,
    template: str,
    dedupe_key: str,
    payload: dict[str, Any],
    channel: str = "email",
    send_after: datetime | None = None,
) -> bool:
    if template not in TEMPLATES:
        raise ValueError(f"unknown template {template}")
    stmt = (
        insert(Notification)
        .values(
            user_id=user_id,
            channel=channel,
            template=template,
            dedupe_key=dedupe_key,
            payload=payload,
            status="queued",
            send_after=send_after or datetime.now(UTC),
        )
        .on_conflict_do_nothing(index_elements=["user_id", "dedupe_key"])
        .returning(Notification.id)
    )
    return s.execute(stmt).scalar_one_or_none() is not None


def in_quiet_hours(now_utc: datetime, tz: str) -> bool:
    local = now_utc.astimezone(ZoneInfo(tz)).time()
    return local >= QUIET_START or local < QUIET_END


def next_allowed(now_utc: datetime, tz: str) -> datetime:
    local = now_utc.astimezone(ZoneInfo(tz))
    target = local.replace(hour=8, minute=0, second=0, microsecond=0)
    if local.time() >= QUIET_END:
        target += timedelta(days=1)
    return target.astimezone(UTC)


def dispatch_due(
    s: Session,
    provider: EmailProvider | None = None,
    now: datetime | None = None,
    limit: int = 200,
    user_id: uuid.UUID | None = None,
) -> int:
    provider = provider or get_email_provider(get_settings())
    now = now or datetime.now(UTC)
    q = select(Notification).where(Notification.status == "queued", Notification.send_after <= now)
    if user_id is not None:
        q = q.where(Notification.user_id == user_id)
    due = s.scalars(q.order_by(Notification.send_after).limit(limit).with_for_update(skip_locked=True)).all()
    sent = 0
    for note in due:
        user = s.get(User, note.user_id)
        if user is None:
            note.status = "suppressed"
            continue
        prefs = s.get(NotificationPrefs, user.id) or NotificationPrefs(user_id=user.id)
        pref = PREF_FOR_TEMPLATE.get(note.template)
        if pref and not getattr(prefs, pref, True):
            note.status = "suppressed"
            continue
        if note.channel == "sms":
            if not prefs.sms_enabled:
                note.status = "suppressed"
                continue
            if in_quiet_hours(now, user.timezone):
                note.send_after = next_allowed(now, user.timezone)
                continue
            note.status = "suppressed"  # SMS provider is Phase 2 (Twilio); never silently 'sent'
            continue
        if note.channel == "in_app":
            note.status, note.sent_at = "sent", now
            continue
        try:
            note.provider_ref = provider.send(user.email, render(note.template, note.payload), note.template)
            note.status, note.sent_at = "sent", now
            sent += 1
        except Exception as e:  # noqa: BLE001 - provider errors are recorded, not raised
            note.status = "failed"
            log(logger, "notify.failed", template=note.template, error_type=type(e).__name__)
    return sent
