"""Claim state machine (BLUEPRINT §11, with review amendments in ADR-0003).

R1: `submitted_by_user` can only be entered by an actor of kind "user".
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Literal

ClaimStatus = Literal[
    "started",
    "preparing",
    "ready",
    "submitted_by_user",
    "info_requested",
    "approved",
    "paid",
    "denied",
    "abandoned",
    "expired",
]
Actor = Literal["user", "system", "support"]

STATUSES: tuple[ClaimStatus, ...] = (
    "started",
    "preparing",
    "ready",
    "submitted_by_user",
    "info_requested",
    "approved",
    "paid",
    "denied",
    "abandoned",
    "expired",
)

TRANSITIONS: dict[ClaimStatus, frozenset[ClaimStatus]] = {
    # ADR-0003: started/preparing → submitted_by_user allowed (users may file without our checklist)
    "started": frozenset({"preparing", "ready", "submitted_by_user", "abandoned", "expired"}),
    "preparing": frozenset({"ready", "submitted_by_user", "abandoned", "expired"}),
    "ready": frozenset({"submitted_by_user", "abandoned", "expired"}),
    "submitted_by_user": frozenset({"info_requested", "approved", "denied", "paid"}),
    "info_requested": frozenset({"submitted_by_user", "denied", "abandoned"}),
    "approved": frozenset({"paid", "denied"}),
    "abandoned": frozenset({"started"}),
    # ADR-0003: a user who filed before the deadline but tells us later is not stuck
    "expired": frozenset({"submitted_by_user"}),
    "paid": frozenset(),
    "denied": frozenset(),
}

USER_SETTABLE: frozenset[ClaimStatus] = frozenset(
    {"preparing", "submitted_by_user", "info_requested", "approved", "paid", "denied", "started"}
)
SYSTEM_SETTABLE: frozenset[ClaimStatus] = frozenset({"ready", "abandoned", "expired"})
TERMINAL: frozenset[ClaimStatus] = frozenset({"paid", "denied"})


class InvalidTransition(Exception):
    def __init__(self, from_status: str, to_status: str, reason: str = "not allowed") -> None:
        super().__init__(f"{from_status} → {to_status}: {reason}")
        self.from_status = from_status
        self.to_status = to_status
        self.reason = reason


def check_transition(from_status: ClaimStatus, to_status: ClaimStatus, actor: Actor) -> None:
    if to_status not in TRANSITIONS[from_status]:
        raise InvalidTransition(from_status, to_status)
    if to_status == "submitted_by_user" and actor != "user":
        raise InvalidTransition(from_status, to_status, "only the user can record a submission (R1)")
    if actor == "user" and to_status not in USER_SETTABLE:
        raise InvalidTransition(from_status, to_status, "status is set by the system")
    if actor == "system" and to_status not in SYSTEM_SETTABLE:
        raise InvalidTransition(from_status, to_status, "status is set by the user")


def next_reminder(
    status: ClaimStatus,
    entered_at: datetime,
    reminders_sent: int,
    *,
    kind: Literal["property", "settlement"],
    typical_processing_days: int | None = None,
) -> datetime | None:
    """Next reminder time per §11.3, or None when the schedule is exhausted."""
    if status in ("started", "preparing"):
        offsets = [2, 7, 21]
        return entered_at + timedelta(days=offsets[reminders_sent]) if reminders_sent < len(offsets) else None
    if status == "ready":
        offsets = [1, 5]
        return entered_at + timedelta(days=offsets[reminders_sent]) if reminders_sent < len(offsets) else None
    if status == "submitted_by_user":
        if kind == "property":
            if reminders_sent >= 4:
                return None
            first = typical_processing_days or 90
            return entered_at + timedelta(days=first + 30 * reminders_sent)
        if reminders_sent >= 3:
            return None
        return entered_at + timedelta(days=60 * (reminders_sent + 1))
    return None


ABANDON_AFTER = timedelta(days=90)
