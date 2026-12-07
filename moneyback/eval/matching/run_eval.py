"""Golden-set evaluation (§17.2). Applies blocking + scoring exactly as production does.

CI fails if `likely` precision < 0.95 or overall recall drops > 2 points vs baseline.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any

from mb_core import matching as mm
from mb_core import normalize as n

ROOT = Path(__file__).resolve().parents[2]


def to_profile(p: dict[str, Any]) -> mm.ProfileView:
    names = [
        mm.NameVariant(
            x["kind"], n.name_key(x["first"]), n.name_key(x.get("middle", "")), n.name_key(x["last"])
        )
        for x in p["names"]
    ]
    addrs = []
    for i, a in enumerate(p["addresses"]):
        na = n.normalize_address(a["street"], a["city"], a["state"], a["zip"])
        addrs.append(
            mm.ProfileAddress(
                f"a{i}", na.street_norm, na.city_norm, na.state, na.zip5, a["from_year"], a["to_year"]
            )
        )
    return mm.ProfileView(names, addrs, [n.business_norm(e) for e in p["entities"]])


def to_record(r: dict[str, Any]) -> mm.RecordView:
    na = n.normalize_address(r["street"], r["city"], r["state"], r["zip"])
    biz = r["owner_type"] == "business"
    return mm.RecordView(
        owner_type=r["owner_type"],
        first_norm="" if biz else n.name_key(r["first"]),
        middle_norm="" if biz else n.name_key(r["middle"]),
        last_norm="" if biz else n.name_key(r["last"]),
        business_norm=n.business_norm(f"{r['last']} LLC") if biz else "",
        street_norm=na.street_norm,
        city_norm=na.city_norm,
        addr_state=na.state,
        zip5=na.zip5,
        holder_norm=n.business_norm(r["holder"]),
        reported_year=r["year"],
    )


def blocked(variants: list[mm.NameVariant], rec: mm.RecordView) -> bool:
    if rec.owner_type == "business":
        return False
    for v in variants:
        if v.first_initial == rec.first_norm[:1] and (
            v.last == rec.last_norm or v.last_phonetic == n.phonetic(rec.last_norm)
        ):
            return True
    return False


def evaluate(rows: list[dict[str, Any]]) -> dict[str, Any]:
    tp: defaultdict[str, int] = defaultdict(int)
    fp: defaultdict[str, int] = defaultdict(int)
    pos = 0
    found_any = 0
    by_tag: dict[str, dict[str, int]] = defaultdict(lambda: {"n": 0, "likely": 0, "possible": 0})
    for row in rows:
        prof = to_profile(row["profile"])
        rec = to_record(row["record"])
        variants = mm.expand_name_variants(prof.names)
        res = mm.best_for_record(variants, prof, rec) if blocked(variants, rec) else None
        tier = res.tier if res else None
        tag = row["tags"][0]
        by_tag[tag]["n"] += 1
        if tier:
            by_tag[tag][tier] += 1
        if row["is_match"]:
            pos += 1
            if tier:
                found_any += 1
                tp[tier] += 1
        elif tier:
            fp[tier] += 1
    out: dict[str, Any] = {"pairs": len(rows), "positives": pos, "matcher_version": mm.MATCHER_VERSION}
    for t in ("likely", "possible"):
        denom = tp[t] + fp[t]
        out[f"{t}_precision"] = round(tp[t] / denom, 4) if denom else 1.0
        out[f"{t}_count"] = denom
    out["recall_any"] = round(found_any / pos, 4) if pos else 0.0
    out["recall_likely"] = round(tp["likely"] / pos, 4) if pos else 0.0
    out["by_scenario"] = dict(sorted(by_tag.items()))
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--golden", default=str(ROOT / "eval/matching/golden.jsonl"))
    ap.add_argument("--baseline", default=str(ROOT / "eval/baseline.json"))
    ap.add_argument("--write-baseline", action="store_true")
    a = ap.parse_args()
    rows = [json.loads(line) for line in Path(a.golden).read_text().splitlines() if line.strip()]
    res = evaluate(rows)
    print(json.dumps(res, indent=2))
    if a.write_baseline:
        Path(a.baseline).write_text(
            json.dumps(
                {
                    "recall_any": res["recall_any"],
                    "likely_precision": res["likely_precision"],
                    "matcher_version": res["matcher_version"],
                },
                indent=2,
            )
            + "\n"
        )
        return 0
    fails = []
    if res["likely_precision"] < 0.95:
        fails.append(f"likely precision {res['likely_precision']} < 0.95")
    base = Path(a.baseline)
    if base.exists():
        b = json.loads(base.read_text())
        if res["recall_any"] < b["recall_any"] - 0.02:
            fails.append(f"recall {res['recall_any']} dropped > 2 points vs baseline {b['recall_any']}")
    for f in fails:
        print("FAIL:", f, file=sys.stderr)
    return 1 if fails else 0


if __name__ == "__main__":
    raise SystemExit(main())
