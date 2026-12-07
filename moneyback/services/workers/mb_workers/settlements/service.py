from __future__ import annotations

import uuid
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

from mb_core.config import get_settings
from mb_core.db.models import FeatureFlag, LlmCall, Settlement
from mb_core.db.session import session_scope

from mb_workers.settlements.extract import extract


def run_extraction(settlement_id: uuid.UUID) -> str:
    """Draft-only. Never publishes (ADR-6). Requires the server-side llm_extraction flag."""
    settings = get_settings()
    with session_scope() as s:
        flag = s.get(FeatureFlag, "llm_extraction")
        st = s.get(Settlement, settlement_id)
        if st is None:
            raise LookupError("settlement not found")
        if not (flag and flag.enabled):
            return "disabled"
        if st.status not in ("discovered", "draft", "draft_failed") or not st.source_text:
            return "skipped"
        text = st.source_text
    res = extract(settings, text)
    with session_scope() as s:
        st = s.get(Settlement, settlement_id)
        assert st is not None
        for c in res.calls:
            s.add(
                LlmCall(
                    purpose="settlement_extract",
                    model=settings.llm_model,
                    prompt_version=res.prompt_version,
                    input_tokens=c.get("input_tokens"),
                    output_tokens=c.get("output_tokens"),
                    settlement_id=settlement_id,
                    ok=res.ok,
                )
            )
        if not res.ok or res.doc is None:
            st.status = "draft_failed"
            return "draft_failed"
        d = res.doc
        st.title, st.defendant = d["title"], d["defendant"]
        st.court, st.case_number, st.administrator = (
            d.get("court"),
            d.get("case_number"),
            d.get("administrator"),
        )
        st.claim_url = d.get("claim_url") or st.claim_url
        st.deadline_tz = d.get("deadline_tz")
        if d.get("claim_deadline"):
            tz = ZoneInfo(d.get("deadline_tz") or "America/New_York")
            day = datetime.fromisoformat(d["claim_deadline"])
            st.claim_deadline = day.replace(hour=23, minute=59, tzinfo=tz).astimezone(UTC)
        st.proof_required = d.get("proof_required")
        st.third_party_policy = d.get("third_party_policy", "unknown")
        st.payout_estimate_text = d.get("payout_estimate_text")
        st.criteria = d["criteria_doc"]
        st.extracted_by = "llm"
        st.status = "draft"
        return "draft"
