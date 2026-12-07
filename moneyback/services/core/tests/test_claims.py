from datetime import UTC, datetime, timedelta

import pytest
from mb_core import claims as c


def test_user_can_submit_but_system_cannot():
    c.check_transition("ready", "submitted_by_user", "user")
    with pytest.raises(c.InvalidTransition, match="R1"):
        c.check_transition("ready", "submitted_by_user", "system")
    with pytest.raises(c.InvalidTransition):
        c.check_transition("ready", "submitted_by_user", "support")


def test_invalid_transitions():
    with pytest.raises(c.InvalidTransition):
        c.check_transition("paid", "started", "user")
    with pytest.raises(c.InvalidTransition, match="system"):
        c.check_transition("started", "abandoned", "user")
    with pytest.raises(c.InvalidTransition, match="user"):
        c.check_transition("submitted_by_user", "paid", "system")


def test_amended_transitions():
    c.check_transition("expired", "submitted_by_user", "user")
    c.check_transition("preparing", "submitted_by_user", "user")
    c.check_transition("abandoned", "started", "user")


def test_every_status_has_transition_entry():
    assert set(c.TRANSITIONS) == set(c.STATUSES)


def test_reminder_schedule():
    t0 = datetime(2026, 1, 1, tzinfo=UTC)
    assert c.next_reminder("started", t0, 0, kind="property") == t0 + timedelta(days=2)
    assert c.next_reminder("started", t0, 3, kind="property") is None
    assert c.next_reminder("ready", t0, 1, kind="property") == t0 + timedelta(days=5)
    assert c.next_reminder("ready", t0, 2, kind="property") is None
    assert c.next_reminder(
        "submitted_by_user", t0, 0, kind="property", typical_processing_days=60
    ) == t0 + timedelta(days=60)
    assert c.next_reminder("submitted_by_user", t0, 1, kind="property") == t0 + timedelta(days=120)
    assert c.next_reminder("submitted_by_user", t0, 4, kind="property") is None
    assert c.next_reminder("submitted_by_user", t0, 0, kind="settlement") == t0 + timedelta(days=60)
    assert c.next_reminder("submitted_by_user", t0, 3, kind="settlement") is None
    assert c.next_reminder("paid", t0, 0, kind="property") is None
