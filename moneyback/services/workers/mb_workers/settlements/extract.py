"""LLM settlement extraction → DRAFT only (ADR-6: humans publish).

Validation: JSON Schema → date sanity → one retry with errors → else draft_failed.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import date
from importlib import resources
from pathlib import Path
from typing import Any

import httpx
import jsonschema
from mb_core.config import Settings
from mb_core.copy_rules import find_banned
from mb_core.eligibility import criteria_schema, validate_criteria
from referencing import Registry, Resource

PROMPT_PATH = Path(__file__).resolve().parents[2] / "prompts" / "settlement_extract.md"
ANTHROPIC_URL = "https://api.anthropic.com/v1/messages"


def prompt_text() -> tuple[str, str]:
    raw = PROMPT_PATH.read_text()
    m = re.search(r"prompt_version:\s*(\S+)", raw)
    version = m.group(1) if m else "unknown"
    body = re.sub(r"<!--.*?-->\s*", "", raw, flags=re.S)
    return version, body


def extraction_schema() -> dict[str, Any]:
    data: dict[str, Any] = json.loads(
        resources.files("mb_core").joinpath("schemas/settlement_extraction.schema.json").read_text()
    )
    return data


def validate_extraction(doc: Any, today: date) -> list[str]:
    schema = extraction_schema()
    crit = criteria_schema()
    registry: Registry = Registry().with_resource(crit["$id"], Resource.from_contents(crit))
    registry = registry.with_resource("settlement_criteria.schema.json", Resource.from_contents(crit))
    v = jsonschema.Draft202012Validator(schema, registry=registry, format_checker=jsonschema.FormatChecker())
    errors = [f"{'/'.join(map(str, e.absolute_path)) or '$'}: {e.message}" for e in v.iter_errors(doc)]
    if errors:
        return errors
    errors += validate_criteria(doc["criteria_doc"])
    dl = doc.get("claim_deadline")
    if dl and date.fromisoformat(dl) <= today:
        errors.append("claim_deadline is not in the future")
    for c in doc["criteria_doc"]["criteria"]:
        if find_banned(c["question"]):
            errors.append(f"criteria/{c['id']}: banned phrase in question")
    return errors


@dataclass
class ExtractionResult:
    ok: bool
    doc: dict[str, Any] | None
    errors: list[str]
    calls: list[dict[str, Any]]
    prompt_version: str


def _call(settings: Settings, system: str, user: str) -> tuple[str, dict[str, Any]]:
    r = httpx.post(
        ANTHROPIC_URL,
        headers={
            "x-api-key": settings.anthropic_api_key,
            "anthropic-version": "2023-06-01",
            "content-type": "application/json",
        },
        json={
            "model": settings.llm_model,
            "max_tokens": 4096,
            "temperature": 0,
            "system": system,
            "messages": [{"role": "user", "content": user}],
        },
        timeout=60,
    )
    r.raise_for_status()
    body = r.json()
    text = "".join(b.get("text", "") for b in body.get("content", []) if b.get("type") == "text")
    return text, body.get("usage", {})


def _parse_json(text: str) -> Any:
    m = re.search(r"\{.*\}", text, flags=re.S)
    if not m:
        raise ValueError("no JSON object in response")
    return json.loads(m.group(0))


def extract(settings: Settings, notice_text: str, today: date | None = None) -> ExtractionResult:
    today = today or date.today()
    version, system = prompt_text()
    schema = json.dumps(extraction_schema() | {"$defs": {"criteria": criteria_schema()}})
    user = f"JSON Schema:\n{schema}\n\nSettlement notice text:\n<notice>\n{notice_text[:150_000]}\n</notice>"
    calls: list[dict[str, Any]] = []
    errors: list[str] = []
    for attempt in range(2):
        prompt = (
            user
            if attempt == 0
            else user + "\n\nYour previous output had these errors; fix them:\n" + "\n".join(errors)
        )
        text, usage = _call(settings, system, prompt)
        calls.append({"input_tokens": usage.get("input_tokens"), "output_tokens": usage.get("output_tokens")})
        try:
            doc = _parse_json(text)
        except (ValueError, json.JSONDecodeError) as e:
            errors = [f"invalid JSON: {e}"]
            continue
        errors = validate_extraction(doc, today)
        if not errors:
            return ExtractionResult(True, doc, [], calls, version)
    return ExtractionResult(False, None, errors, calls, version)
