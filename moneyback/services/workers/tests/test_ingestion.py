import csv
import uuid
from pathlib import Path

import pytest
from mb_core.db.models import DataSource, IngestionRun, Match, Profile, User
from mb_core.db.session import session_scope
from mb_workers.ingestion import pipeline
from mb_workers.ingestion.adapters import get_adapter
from mb_workers.ingestion.adapters.base import Reject, parse_amount_cents, parse_year
from sqlalchemy import select, text

from tools.synth import generate as synth

TX_HEADER = synth.HEADERS["TX"]


def _tx_file(tmp: Path, rows: list[dict[str, str]], name: str = "tx.csv") -> Path:
    p = tmp / name
    with p.open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=TX_HEADER)
        w.writeheader()
        w.writerows(rows)
    return p


def _tx_row(i: int, owner: str = "JANE Q PUBLICO", amount: str = "10.00") -> dict[str, str]:
    return {
        "PROPERTY_ID": f"TXT-{i}",
        "OWNER_NAME": owner,
        "OWNER_ADDRESS": "1 MAIN ST",
        "OWNER_CITY": "AUSTIN",
        "OWNER_STATE": "TX",
        "OWNER_ZIP": "78701",
        "HOLDER": "ACME WIDGETS CO",
        "TYPE": "CK01",
        "AMOUNT": amount,
        "YEAR": "2020",
        "CO_OWNER": "",
    }


def _ops_user() -> uuid.UUID:
    tag = uuid.uuid4().hex[:8]
    with session_scope() as s:
        u = User(clerk_user_id=f"dev_ops_{tag}", email=f"ops-{tag}@example.com", role="ops")
        s.add(u)
        s.flush()
        return u.id


def test_adapters_normalize():
    ca = get_adapter("CA_SCO")
    rec = ca.normalize(
        {
            "PROPERTY_ID": "1",
            "OWNER_NAME": "DOE JANE Q",
            "OWNER_STREET_1": "1 Main Street",
            "OWNER_CITY": "Oakland",
            "OWNER_STATE": "CA",
            "OWNER_ZIP": "94601-0000",
            "HOLDER_NAME": "Bank of Example",
            "PROPERTY_TYPE": "AC01",
            "CASH_REPORTED": "1,234.50",
        }
    )
    assert rec.last_norm == "DOE" and rec.first_norm == "JANE" and rec.amount_cents == 123450
    assert rec.property_type == "bank_account" and rec.street_norm == "1 MAIN ST" and rec.record_url
    biz = ca.normalize({"PROPERTY_ID": "2", "OWNER_NAME": "ACME HOLDINGS LLC", "PROPERTY_TYPE": "ZZ"})
    assert (
        biz.owner_type == "business" and biz.business_norm == "ACME HOLDINGS" and biz.property_type == "other"
    )
    assert isinstance(ca.normalize({"PROPERTY_ID": "", "OWNER_NAME": "X"}), Reject)
    assert isinstance(ca.normalize({"PROPERTY_ID": "3", "OWNER_NAME": ""}), Reject)
    assert isinstance(ca.normalize({"PROPERTY_ID": "3", "OWNER_NAME": "X Y", "CASH_REPORTED": "-5"}), Reject)
    ny = get_adapter("NY_OSC").normalize(
        {"OUF_ID": "9", "LAST_NAME": "DOE", "FIRST_NAME": "JOHN", "AMOUNT_RANGE": "Over $100"}
    )
    assert ny.amount_cents is None and ny.amount_band == "Over $100" and ny.first_norm == "JOHN"
    tx = get_adapter("TX_CPA").normalize(_tx_row(1))
    assert (tx.first_norm, tx.middle_norm, tx.last_norm) == ("JANE", "Q", "PUBLICO")
    assert parse_amount_cents("abc") is None and parse_amount_cents("") is None and parse_year("x") is None
    with pytest.raises(KeyError):
        get_adapter("ZZ_NONE")


def test_unapproved_source_is_refused(tmp_path):
    with session_scope() as s:
        if s.get(DataSource, "ZZ_TEST") is None:
            s.add(
                DataSource(
                    code="ZZ_TEST",
                    state="ZZ",
                    kind="unclaimed_property",
                    method="manual_upload",
                    status="planned",
                    legal_approved=False,
                )
            )
    with pytest.raises(pipeline.SourceNotApproved):
        pipeline.ingest_file("ZZ_TEST", _tx_file(tmp_path, [_tx_row(1)]))
    with pytest.raises(pipeline.SourceNotApproved):
        pipeline.assert_source_ingestible(None, "NOPE")


def test_drift_parse_rate_review_approve_rollback_and_rematch(tmp_path, records):
    base = [_tx_row(i) for i in range(100)]
    # 1) schema drift fails
    drift = tmp_path / "drift.csv"
    drift.write_text("PROPERTY_ID,SURPRISE\n1,2\n")
    assert pipeline.ingest_file("TX_CPA", drift).status == "failed"
    # 2) <98% parse rate fails
    bad = base[:90] + [dict(_tx_row(1000 + i), OWNER_NAME="") for i in range(10)]
    assert pipeline.ingest_file("TX_CPA", _tx_file(tmp_path, bad, "bad.csv")).status == "failed"
    approver = _ops_user()
    # 3) baseline (300 → 100 rows is itself a >20% delta, so ops approves it)
    r1 = pipeline.ingest_file("TX_CPA", _tx_file(tmp_path, base, "base.csv"))
    assert r1.status == "needs_review"
    pipeline.approve_run(r1.run_id, approver)
    # duplicate file is skipped
    assert pipeline.ingest_file("TX_CPA", _tx_file(tmp_path, base, "base2.csv")).skipped_duplicate
    # 4) +50% rows → needs_review (not swapped)
    big = base + [_tx_row(200 + i) for i in range(50)]
    r2 = pipeline.ingest_file("TX_CPA", _tx_file(tmp_path, big, "big.csv"))
    assert r2.status == "needs_review"
    with session_scope() as s:
        assert (
            s.execute(text("SELECT count(*) FROM property_records WHERE source_code='TX_CPA'")).scalar()
            == 100
        )
    pipeline.approve_run(r2.run_id, approver)
    with session_scope() as s:
        assert (
            s.execute(text("SELECT count(*) FROM property_records WHERE source_code='TX_CPA'")).scalar()
            == 150
        )
        assert s.get(IngestionRun, r2.run_id).approved_by == approver
    # 5) rollback restores previous partition
    pipeline.rollback_run(r2.run_id)
    with session_scope() as s:
        assert (
            s.execute(text("SELECT count(*) FROM property_records WHERE source_code='TX_CPA'")).scalar()
            == 100
        )
        assert s.get(IngestionRun, r2.run_id).status == "rolled_back"
    with pytest.raises(RuntimeError):
        pipeline.rollback_run(r2.run_id)
    with pytest.raises(RuntimeError):
        pipeline.approve_run(r1.run_id, approver)
    # restore the synthetic TX file so other tests see the usual data
    res = pipeline.ingest_file("TX_CPA", synth.write_state_file("TX", tmp_path / "restore", 300, 99))
    assert res.status in ("swapped", "needs_review")
    if res.status == "needs_review":
        pipeline.approve_run(res.run_id, approver)


def test_rematch_marks_gone_when_record_disappears(tmp_path, records, make_user):
    from helpers import scan, setup_profile

    api = make_user()
    setup_profile(
        api,
        first="Jane",
        middle="Q",
        last="Publico",
        street="1 Main St",
        city="Austin",
        state="TX",
        zip5="78701",
        years=(2018, 2021),
        entity="Acme Widgets Co",
    )
    with session_scope() as s:
        s.execute(text("DELETE FROM ingestion_runs WHERE source_code='TX_CPA' AND status <> 'swapped'"))
    rows = [_tx_row(5000 + i, owner="JANE Q PUBLICO" if i == 0 else f"PERSON{i} OTHER") for i in range(300)]
    first = pipeline.ingest_file("TX_CPA", _tx_file(tmp_path, rows, "g1.csv"))
    if first.status == "needs_review":
        pipeline.approve_run(first.run_id, _ops_user())
    scan(api)
    tx = api.get("/v1/matches?state=TX").json()["items"]
    assert len(tx) == 1 and tx[0]["tier"] == "likely"
    rows2 = [_tx_row(5000 + i, owner=f"PERSON{i} OTHER") for i in range(1, 300)] + [
        _tx_row(9999, owner="NEW PERSON")
    ]
    second = pipeline.ingest_file("TX_CPA", _tx_file(tmp_path, rows2, "g2.csv"))
    assert second.status == "swapped"
    from mb_workers.tasks import rematch_source

    assert rematch_source("TX_CPA", str(second.run_id)) >= 1
    m = api.get(f"/v1/matches/{tx[0]['id']}").json()
    assert m["status"] == "gone" and "no longer listed" in m["status_note"]
    summary = api.get("/v1/matches/summary").json()
    assert "TX" not in summary["states"]  # BR7
    with session_scope() as s:
        assert s.get(Match, uuid.UUID(tx[0]["id"])) is not None
        assert s.scalars(select(Profile)).first() is not None
