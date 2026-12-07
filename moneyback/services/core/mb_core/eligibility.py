"""Settlement eligibility evaluation (BLUEPRINT §10.3, R12).

R12: never 'eligible' unless the user affirmed every *required* criterion. For
logic='any' we therefore require a 'yes' to at least one required criterion AND no
unanswered required criterion (ADR-0003 resolves the §10.3/R12 tension conservatively).
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from importlib import resources
from typing import Any, Literal

import jsonschema

Answer = Literal["yes", "no", "not_sure"]
Result = Literal["eligible", "likely_proof_needed", "not_eligible", "incomplete"]


def criteria_schema() -> dict[str, Any]:
    text = resources.files("mb_core").joinpath("schemas/settlement_criteria.schema.json").read_text()
    data: dict[str, Any] = json.loads(text)
    return data


def validate_criteria(doc: Mapping[str, Any]) -> list[str]:
    validator = jsonschema.Draft202012Validator(criteria_schema(), format_checker=jsonschema.FormatChecker())
    errors = [
        f"{'/'.join(str(p) for p in e.absolute_path) or '$'}: {e.message}" for e in validator.iter_errors(doc)
    ]
    ids = [c.get("id") for c in doc.get("criteria", []) if isinstance(c, Mapping)]
    if len(ids) != len(set(ids)):
        errors.append("criteria: duplicate ids")
    for c in doc.get("criteria", []):
        params = c.get("params", {}) if isinstance(c, Mapping) else {}
        if params.get("date_from") and params.get("date_to") and params["date_from"] > params["date_to"]:
            errors.append(f"criteria/{c.get('id')}: date_from after date_to")
    return errors


def evaluate(criteria_doc: Mapping[str, Any], answers: Mapping[str, Answer], proof_required: str) -> Result:
    criteria = list(criteria_doc["criteria"])
    required = [c for c in criteria if c["required"]]
    if not required:
        required = criteria
    req_answers = [answers.get(c["id"]) for c in required]
    logic = criteria_doc["logic"]

    if logic == "all":
        if any(a == "no" for a in req_answers):
            return "not_eligible"
        if all(a == "yes" for a in req_answers):
            return _eligible(proof_required)
        return "incomplete"

    # logic == "any"
    if all(a == "no" for a in req_answers):
        return "not_eligible"
    if any(a is None for a in req_answers):
        return "incomplete"
    if any(a == "yes" for a in req_answers):
        return _eligible(proof_required)
    return "incomplete"


def _eligible(proof_required: str) -> Result:
    return "likely_proof_needed" if proof_required == "required" else "eligible"
