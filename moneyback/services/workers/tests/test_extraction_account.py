import json
import uuid
from datetime import date

import httpx
import respx
from mb_core.config import Settings
from mb_core.db.models import FeatureFlag, LlmCall, Settlement, User
from mb_core.db.session import session_scope
from mb_workers.settlements import extract as ex

GOOD = {
    "title": "Example Widget Settlement",
    "defendant": "Example Widgets Co",
    "court": None,
    "case_number": None,
    "administrator": "Example Admin",
    "claim_url": "https://example.com/claim",
    "claim_deadline": "2031-03-01",
    "deadline_tz": None,
    "proof_required": "optional",
    "third_party_policy": "user_must_file",
    "payout_estimate_text": None,
    "criteria_doc": {
        "logic": "all",
        "criteria": [
            {
                "id": "owned",
                "type": "owned_product",
                "question": "Did you buy an Example widget from 2019 to 2021?",
                "required": True,
                "params": {"date_from": "2019-01-01", "date_to": "2021-12-31"},
            }
        ],
    },
}


def _resp(doc):
    return httpx.Response(
        200,
        json={
            "content": [{"type": "text", "text": json.dumps(doc)}],
            "usage": {"input_tokens": 100, "output_tokens": 50},
        },
    )


def test_prompt_is_versioned():
    v, body = ex.prompt_text()
    assert v == "settlement_extract/v1" and "Return ONLY JSON" in body and "<!--" not in body


def test_validate_extraction():
    assert ex.validate_extraction(GOOD, date(2026, 1, 1)) == []
    past = dict(GOOD, claim_deadline="2020-01-01")
    assert any("future" in e for e in ex.validate_extraction(past, date(2026, 1, 1)))
    banned = json.loads(json.dumps(GOOD))
    banned["criteria_doc"]["criteria"][0]["question"] = "You are owed money if you bought one?"
    assert any("banned" in e for e in ex.validate_extraction(banned, date(2026, 1, 1)))
    assert ex.validate_extraction({"title": "x"}, date(2026, 1, 1))


@respx.mock
def test_extract_retries_once_then_succeeds():
    route = respx.post(ex.ANTHROPIC_URL).mock(
        side_effect=[
            httpx.Response(200, json={"content": [{"type": "text", "text": "not json"}]}),
            _resp(GOOD),
        ]
    )
    res = ex.extract(Settings(anthropic_api_key="k", llm_model="m"), "notice text", today=date(2026, 1, 1))
    assert res.ok and res.doc["defendant"] == "Example Widgets Co" and len(res.calls) == 2
    sent = json.loads(route.calls[0].request.content)
    assert sent["temperature"] == 0 and sent["model"] == "m"
    assert route.calls[0].request.headers["anthropic-version"] == "2023-06-01"


@respx.mock
def test_extract_fails_to_draft_failed_and_service_flow():
    from mb_workers.settlements.service import run_extraction

    with session_scope() as s:
        u = User(clerk_user_id="dev_" + uuid.uuid4().hex[:10], email=f"x{uuid.uuid4().hex[:6]}@example.com")
        s.add(u)
        st = Settlement(
            slug=f"llm-{uuid.uuid4().hex[:6]}",
            title="t",
            defendant="d",
            status="discovered",
            source_text="Official notice text",
            criteria={"logic": "all", "criteria": []},
        )
        s.add(st)
        s.flush()
        sid = st.id
        s.get(FeatureFlag, "llm_extraction").enabled = False
    assert run_extraction(sid) == "disabled"
    with session_scope() as s:
        s.get(FeatureFlag, "llm_extraction").enabled = True
    respx.post(ex.ANTHROPIC_URL).mock(return_value=_resp({"bad": True}))
    assert run_extraction(sid) == "draft_failed"
    respx.post(ex.ANTHROPIC_URL).mock(return_value=_resp(GOOD))
    assert run_extraction(sid) == "draft"
    with session_scope() as s:
        st = s.get(Settlement, sid)
        assert (
            st.status == "draft" and st.extracted_by == "llm" and st.reviewed_by is None
        )  # never auto-published
        assert st.claim_deadline is not None and st.third_party_policy == "user_must_file"
        assert s.query(LlmCall).filter(LlmCall.settlement_id == sid).count() >= 3
        s.get(FeatureFlag, "llm_extraction").enabled = False


def test_export_is_not_built_for_an_account_being_deleted(make_user):
    """Review finding: an export racing a purge could leave a PII file behind."""
    import uuid

    from mb_core.db.models import DataExport, User
    from mb_core.db.session import session_scope
    from mb_workers.account import build_export
    from sqlalchemy import func

    api = make_user()
    with session_scope() as s:
        ex = DataExport(user_id=uuid.UUID(api.user_id), status="queued")
        s.add(ex)
        s.flush()
        export_id = ex.id
        s.get(User, uuid.UUID(api.user_id)).deleted_requested_at = func.now()
    assert build_export(export_id) == ""
    with session_scope() as s:
        ex = s.get(DataExport, export_id)
        assert ex.status == "failed" and ex.storage_key is None
