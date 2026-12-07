import json
import uuid
from datetime import UTC, datetime, timedelta

import httpx
import respx
from mb_core.config import Settings
from mb_core.db.models import Claim, Notification, NotificationPrefs, Settlement, User
from mb_core.db.session import session_scope
from mb_workers.notifications import service as notify
from mb_workers.notifications.providers import OutboxProvider, PostmarkProvider
from mb_workers.notifications.templates import TEMPLATES, render
from sqlalchemy import select


def _user(email: str) -> uuid.UUID:
    with session_scope() as s:
        u = User(clerk_user_id="dev_" + uuid.uuid4().hex[:12], email=email, timezone="America/Los_Angeles")
        s.add(u)
        s.flush()
        s.add(NotificationPrefs(user_id=u.id))
        return u.id


class Capture:
    def __init__(self) -> None:
        self.sent: list[tuple[str, str]] = []

    def send(self, to, msg, tag):
        self.sent.append((to, msg.subject))
        return f"ref{len(self.sent)}"


def test_templates_render_with_footer_and_no_banned_copy():
    from mb_core.copy_rules import find_banned

    for t in TEMPLATES:
        r = render(
            t,
            {
                "match_count": 1,
                "count": 2,
                "settlements": 1,
                "url": "https://x",
                "status": "ready",
                "deadline": "2030-01-01",
                "title": "T",
                "result": "verified",
            },
        )
        assert "Social Security" in r.text and not find_banned(r.subject + r.text)


def test_dedupe_prefs_and_dispatch(tmp_path):
    uid = _user(f"n-{uuid.uuid4().hex[:6]}@example.com")
    cap = Capture()
    with session_scope() as s:
        assert notify.enqueue(s, uid, "scan_complete", "k1", {"match_count": 1, "url": "u"})
        assert not notify.enqueue(s, uid, "scan_complete", "k1", {"match_count": 1, "url": "u"})
        notify.enqueue(
            s, uid, "monthly_digest", "k2", {"count": 1, "settlements": 0, "url": "u"}
        )  # marketing off
        notify.enqueue(s, uid, "scan_complete", "k3", {"match_count": 1, "url": "u"}, channel="in_app")
        notify.enqueue(s, uid, "claim_reminder", "k4", {"status": "x", "url": "u"}, channel="sms")
        notify.dispatch_due(s, cap, user_id=uid)
    with session_scope() as s:
        st = {
            n.dedupe_key: n.status for n in s.scalars(select(Notification).where(Notification.user_id == uid))
        }
    assert st == {"k1": "sent", "k2": "suppressed", "k3": "sent", "k4": "suppressed"}
    assert len(cap.sent) == 1
    import pytest

    with pytest.raises(ValueError):
        with session_scope() as s:
            notify.enqueue(s, uid, "nope", "k9", {})


def test_quiet_hours():
    tz = "America/New_York"
    late = datetime(2026, 6, 1, 3, 0, tzinfo=UTC)  # 23:00 NY
    noon = datetime(2026, 6, 1, 16, 0, tzinfo=UTC)
    assert notify.in_quiet_hours(late, tz) and not notify.in_quiet_hours(noon, tz)
    nxt = notify.next_allowed(late, tz)
    assert nxt.astimezone().hour >= 0 and nxt > late and (nxt - late) < timedelta(hours=10)
    early = datetime(2026, 6, 1, 9, 0, tzinfo=UTC)  # 05:00 NY
    assert notify.next_allowed(early, tz) == datetime(2026, 6, 1, 12, 0, tzinfo=UTC)


def test_sms_quiet_hours_defer():
    uid = _user(f"sms-{uuid.uuid4().hex[:6]}@example.com")
    with session_scope() as s:
        s.get(NotificationPrefs, uid).sms_enabled = True
        notify.enqueue(
            s,
            uid,
            "claim_reminder",
            "sms1",
            {"status": "x", "url": "u"},
            channel="sms",
            send_after=datetime(2026, 1, 1, tzinfo=UTC),
        )
        notify.dispatch_due(s, Capture(), now=datetime(2026, 6, 1, 7, 0, tzinfo=UTC), user_id=uid)  # 00:00 LA
        n = s.scalars(select(Notification).where(Notification.user_id == uid)).one()
        assert n.status == "queued" and n.send_after > datetime(2026, 6, 1, 7, 0, tzinfo=UTC)


@respx.mock
def test_postmark_provider_and_failure():
    route = respx.post("https://api.postmarkapp.com/email").mock(
        return_value=httpx.Response(200, json={"MessageID": "pm-1"})
    )
    p = PostmarkProvider(Settings(postmark_server_token="t"))
    assert (
        p.send("a@example.com", render("idv_result", {"result": "verified", "url": "u"}), "idv_result")
        == "pm-1"
    )
    body = json.loads(route.calls[0].request.content)
    assert body["MessageStream"] == "outbound" and "TextBody" in body
    uid = _user(f"pm-{uuid.uuid4().hex[:6]}@example.com")
    respx.post("https://api.postmarkapp.com/email").mock(return_value=httpx.Response(500))
    with session_scope() as s:
        notify.enqueue(s, uid, "idv_result", "f1", {"result": "x", "url": "u"})
        notify.dispatch_due(s, p, user_id=uid)
        assert s.scalars(select(Notification.status).where(Notification.user_id == uid)).one() == "failed"


def test_outbox_provider(tmp_path):
    ref = OutboxProvider(str(tmp_path)).send(
        "a@example.com", render("idv_result", {"result": "x", "url": "u"}), "t"
    )
    assert ref.startswith("outbox-") and list(tmp_path.glob("*.json"))


def test_reminder_sweep_abandon_expire_close():
    from mb_workers.tasks import claim_reminder_sweep, close_settlements, settlement_deadline_sweep

    uid = _user(f"r-{uuid.uuid4().hex[:6]}@example.com")
    now = datetime.now(UTC)
    with session_scope() as s:
        past = Settlement(
            slug=f"past-{uuid.uuid4().hex[:6]}",
            title="Past",
            defendant="X",
            status="published",
            official_url="https://example.com",
            claim_url="https://example.com/c",
            claim_deadline=now - timedelta(hours=1),
            deadline_tz="America/New_York",
            proof_required="none",
            reviewed_by=uid,
            criteria={"logic": "all", "criteria": []},
        )
        soon = Settlement(
            slug=f"soon-{uuid.uuid4().hex[:6]}",
            title="Soon",
            defendant="Y",
            status="published",
            official_url="https://example.com",
            claim_url="https://example.com/c",
            claim_deadline=now + timedelta(days=3, hours=2),
            deadline_tz="America/New_York",
            proof_required="none",
            reviewed_by=uid,
            criteria={"logic": "all", "criteria": []},
        )
        s.add_all([past, soon])
        s.flush()
        old = Claim(
            user_id=uid,
            kind="settlement",
            settlement_id=soon.id,
            status="started",
            status_entered_at=now - timedelta(days=91),
        )
        exp = Claim(
            user_id=uid, kind="settlement", settlement_id=past.id, status="ready", status_entered_at=now
        )
        s.add_all([old, exp])
    out = claim_reminder_sweep()
    assert out["abandoned"] >= 1 and out["expired"] >= 1
    with session_scope() as s:
        c = s.scalars(select(Claim).where(Claim.user_id == uid, Claim.status == "abandoned")).one()
        c.status = "started"
        c.next_reminder_at = now - timedelta(minutes=1)
        c.status_entered_at = now - timedelta(days=2)
    assert claim_reminder_sweep()["reminded"] >= 1
    assert settlement_deadline_sweep() >= 1
    assert close_settlements() >= 1
