import json
from pathlib import Path

from mb_core import eligibility as e

DOC = {
    "logic": "all",
    "criteria": [
        {"id": "owned", "type": "owned_product", "question": "Did you own the product?", "required": True},
        {
            "id": "state",
            "type": "resident_of",
            "question": "Did you live in CA?",
            "required": True,
            "params": {"states": ["CA"]},
        },
        {"id": "extra", "type": "free_text_attest", "question": "Anything else to add?", "required": False},
    ],
}


def test_schema_copy_in_sync():
    root = Path(__file__).resolve().parents[3]
    for name in ("settlement_criteria.schema.json", "settlement_extraction.schema.json"):
        a = json.loads((root / "packages/schemas" / name).read_text())
        b = json.loads((root / "services/core/mb_core/schemas" / name).read_text())
        assert a == b


def test_validate_ok_and_errors():
    assert e.validate_criteria(DOC) == []
    bad = {
        "logic": "some",
        "criteria": [
            {
                "id": "a",
                "type": "owned_product",
                "question": "Q? yes",
                "required": True,
                "params": {"date_from": "2020-01-02", "date_to": "2020-01-01"},
            },
            {"id": "a", "type": "owned_product", "question": "Q? yes", "required": True},
        ],
    }
    errs = e.validate_criteria(bad)
    assert any("logic" in x for x in errs)
    assert any("duplicate" in x for x in errs)
    assert any("date_from" in x for x in errs)


def test_all_logic():
    assert e.evaluate(DOC, {"owned": "yes", "state": "yes"}, "none") == "eligible"
    assert e.evaluate(DOC, {"owned": "yes", "state": "yes"}, "required") == "likely_proof_needed"
    assert e.evaluate(DOC, {"owned": "no", "state": "yes"}, "none") == "not_eligible"
    assert e.evaluate(DOC, {"owned": "yes", "state": "not_sure"}, "none") == "incomplete"
    assert e.evaluate(DOC, {"owned": "yes"}, "none") == "incomplete"


def test_any_logic_requires_all_answered():
    doc = dict(DOC, logic="any")
    assert e.evaluate(doc, {"owned": "yes"}, "none") == "incomplete"
    assert e.evaluate(doc, {"owned": "yes", "state": "no"}, "none") == "eligible"
    assert e.evaluate(doc, {"owned": "no", "state": "no"}, "none") == "not_eligible"
    assert e.evaluate(doc, {"owned": "not_sure", "state": "no"}, "none") == "incomplete"


def test_no_required_criteria_treats_all_as_required():
    doc = {
        "logic": "all",
        "criteria": [{"id": "x", "type": "used_service", "question": "Used it?", "required": False}],
    }
    assert e.evaluate(doc, {"x": "yes"}, "optional") == "eligible"
