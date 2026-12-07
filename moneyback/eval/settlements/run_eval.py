"""LLM extraction eval (§17.3). Calls the live API: run manually / on prompt or model change.

Notices in eval/settlements/notices/ are SYNTHETIC. Real court notices name plaintiffs and must
not be committed (CLAUDE.md: no real PII in the repo); keep them in the access-restricted eval bucket.
"""

from __future__ import annotations

import json
import sys
from datetime import date
from pathlib import Path

from mb_core.config import get_settings
from mb_workers.settlements.extract import extract

ROOT = Path(__file__).resolve().parent


def main() -> int:
    s = get_settings()
    if not s.anthropic_api_key:
        print("ANTHROPIC_API_KEY not set; skipping", file=sys.stderr)
        return 2
    rows = []
    for notice in sorted((ROOT / "notices").glob("*.txt")):
        exp = json.loads(notice.with_suffix("").with_suffix(".expected.json").read_text())
        res = extract(s, notice.read_text(), today=date.today())
        doc = res.doc or {}
        types = sorted({c["type"] for c in doc.get("criteria_doc", {}).get("criteria", [])})
        rows.append(
            {
                "notice": notice.name,
                "schema_valid": res.ok,
                "deadline_match": doc.get("claim_deadline") == exp["claim_deadline"],
                "policy_match": doc.get("third_party_policy") == exp["third_party_policy"],
                "criteria_types_overlap": len(set(types) & set(exp["criteria_types"]))
                / max(len(exp["criteria_types"]), 1),
            }
        )
    n = len(rows)
    summary = {
        "n": n,
        "schema_validity": sum(r["schema_valid"] for r in rows) / n,
        "deadline_exact": sum(r["deadline_match"] for r in rows) / n,
        "criteria_overlap": sum(r["criteria_types_overlap"] for r in rows) / n,
    }
    out = ROOT.parent / "results" / f"{date.today().isoformat()}.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps({"summary": summary, "rows": rows}, indent=2))
    print(json.dumps(summary, indent=2))
    ok = (
        summary["schema_validity"] == 1.0
        and summary["deadline_exact"] >= 0.97
        and summary["criteria_overlap"] >= 0.90
    )
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
