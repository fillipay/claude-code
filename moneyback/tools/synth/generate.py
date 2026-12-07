"""Synthetic data generator (§17.4). Deterministic (seeded). NO real PII.

Produces property files in each adapter's column layout, a labeled golden set for
matching evaluation, demo profiles and synthetic settlements.
"""

from __future__ import annotations

import csv
import json
import random
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from faker import Faker
from mb_core.reference_data import COMMON_SURNAMES, NICKNAME_TO_GROUPS

STATES = {"CA": ("CA_SCO", ","), "NY": ("NY_OSC", "|"), "TX": ("TX_CPA", ",")}
PTYPES = ["AC01", "CK01", "IN01", "SC01", "PR01", "UT01", "MS01"]
HOLDERS = [
    "Example Savings Bank",
    "Sample Mutual Insurance",
    "Placeholder Utilities",
    "Demo Brokerage LLC",
    "Fictional Retail Inc",
    "Test Payroll Services",
    "Acme Widgets Co",
]


@dataclass
class Person:
    first: str
    middle: str
    last: str
    street: str
    city: str
    state: str
    zip5: str
    from_year: int
    to_year: int
    employer: str = ""
    tags: list[str] = field(default_factory=list)


def _faker(seed: int) -> Faker:
    f = Faker("en_US")
    f.seed_instance(seed)
    return f


def _person(f: Faker, rng: random.Random, state: str) -> Person:
    y0 = rng.randint(2000, 2018)
    first = f.first_name().upper()
    return Person(
        first=first,
        middle=rng.choice(["", f.first_name()[:1].upper()]),
        last=f.last_name().upper(),
        street=f.street_address().upper().split(" APT")[0].split(" SUITE")[0],
        city=f.city().upper(),
        state=state,
        zip5=f.zipcode(),
        from_year=y0,
        to_year=y0 + rng.randint(1, 5),
        employer=rng.choice(HOLDERS),
    )


def _owner_string(p: Person, state: str) -> str:
    if state == "TX":
        return " ".join(x for x in (p.first, p.middle, p.last) if x)
    return " ".join(x for x in (p.last, p.first, p.middle) if x)


def _row(
    state: str, pid: str, p: Person, ptype: str, cents: int, holder: str, year: int, business: str = ""
) -> dict[str, str]:
    owner = business or _owner_string(p, state)
    amt = f"{cents / 100:.2f}"
    if state == "CA":
        return {
            "PROPERTY_ID": pid,
            "PROPERTY_TYPE": ptype,
            "CASH_REPORTED": amt,
            "CURRENT_CASH_BALANCE": amt,
            "OWNER_NAME": owner,
            "OWNER_STREET_1": p.street,
            "OWNER_CITY": p.city,
            "OWNER_STATE": p.state,
            "OWNER_ZIP": p.zip5,
            "HOLDER_NAME": holder,
            "DATE_REPORTED": f"{year}-06-30",
        }
    if state == "NY":
        band = "Over $100" if cents >= 10_000 else "Under $100"
        return {
            "OUF_ID": pid,
            "LAST_NAME": business or p.last,
            "FIRST_NAME": "" if business else p.first,
            "MIDDLE_NAME": "" if business else p.middle,
            "ADDRESS": p.street,
            "CITY": p.city,
            "STATE": p.state,
            "ZIP": p.zip5,
            "REPORTED_BY": holder,
            "PROPERTY_CODE": ptype,
            "AMOUNT_RANGE": band,
            "YEAR_REPORTED": str(year),
        }
    return {
        "PROPERTY_ID": pid,
        "OWNER_NAME": owner,
        "OWNER_ADDRESS": p.street,
        "OWNER_CITY": p.city,
        "OWNER_STATE": p.state,
        "OWNER_ZIP": p.zip5,
        "HOLDER": holder,
        "TYPE": ptype,
        "AMOUNT": amt,
        "YEAR": str(year),
        "CO_OWNER": "",
    }


HEADERS = {
    "CA": [
        "PROPERTY_ID",
        "PROPERTY_TYPE",
        "CASH_REPORTED",
        "CURRENT_CASH_BALANCE",
        "OWNER_NAME",
        "OWNER_STREET_1",
        "OWNER_CITY",
        "OWNER_STATE",
        "OWNER_ZIP",
        "HOLDER_NAME",
        "DATE_REPORTED",
    ],
    "NY": [
        "OUF_ID",
        "LAST_NAME",
        "FIRST_NAME",
        "MIDDLE_NAME",
        "ADDRESS",
        "CITY",
        "STATE",
        "ZIP",
        "REPORTED_BY",
        "PROPERTY_CODE",
        "AMOUNT_RANGE",
        "YEAR_REPORTED",
    ],
    "TX": [
        "PROPERTY_ID",
        "OWNER_NAME",
        "OWNER_ADDRESS",
        "OWNER_CITY",
        "OWNER_STATE",
        "OWNER_ZIP",
        "HOLDER",
        "TYPE",
        "AMOUNT",
        "YEAR",
        "CO_OWNER",
    ],
}

# Demo identities for the dev stack and E2E. Fictional; addresses are made up.
DEMO_PEOPLE = [
    Person(
        "MAYA",
        "R",
        "QUILLFEATHER",
        "742 ELM ST",
        "OAKLAND",
        "CA",
        "94601",
        2014,
        2017,
        "Example Savings Bank",
    ),
    Person(
        "ROBERT",
        "",
        "THISTLEWOOD",
        "18 HARBOR RD",
        "ALBANY",
        "NY",
        "12207",
        2005,
        2012,
        "Sample Mutual Insurance",
    ),
]


def planted_rows(state: str) -> list[dict[str, str]]:
    """Records that belong to the demo people (and a few look-alikes that must NOT match)."""
    rows: list[dict[str, str]] = []
    maya, robert = DEMO_PEOPLE
    if state == "CA":
        rows.append(_row("CA", "CA-DEMO-0001", maya, "PR01", 48_250, "Test Payroll Services", 2018))
        rows.append(_row("CA", "CA-DEMO-0002", maya, "AC01", 12_000, "Example Savings Bank", 2016))
        lookalike = Person("MAYA", "", "QUILLFEATHER", "9 OTHER AVE", "FRESNO", "CA", "93650", 1990, 1992)
        rows.append(_row("CA", "CA-DEMO-0003", lookalike, "CK01", 2_500, "Fictional Retail Inc", 2001))
        other = Person("MARCUS", "", "QUILLFEATHER", "742 ELM ST", "OAKLAND", "CA", "94601", 2014, 2017)
        rows.append(_row("CA", "CA-DEMO-0004", other, "CK01", 9_900, "Fictional Retail Inc", 2017))
    if state == "NY":
        bob = Person("BOB", "", "THISTLEWOOD", robert.street, robert.city, "NY", robert.zip5, 0, 0)
        rows.append(_row("NY", "NY-DEMO-0001", bob, "IN01", 150_000, "Sample Mutual Insurance", 2013))
    return rows


def write_state_file(state: str, out_dir: Path, n: int, seed: int) -> Path:
    code, delim = STATES[state]
    f, rng = _faker(seed + sum(map(ord, state))), random.Random(seed * 31 + sum(map(ord, state)))
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"{code}.{'txt' if delim == '|' else 'csv'}"
    with path.open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=HEADERS[state], delimiter=delim)
        w.writeheader()
        for r in planted_rows(state):
            w.writerow(r)
        for i in range(n):
            p = _person(f, rng, state)
            biz = f"{f.last_name().upper()} HOLDINGS LLC" if rng.random() < 0.05 else ""
            w.writerow(
                _row(
                    state,
                    f"{state}-{seed}-{i:07d}",
                    p,
                    rng.choice(PTYPES),
                    rng.randint(500, 250_000),
                    rng.choice(HOLDERS),
                    rng.randint(2000, 2025),
                    biz,
                )
            )
    return path


# ---------------- Golden set ----------------


def _typo(rng: random.Random, s: str) -> str:
    if len(s) < 4:
        return s
    i = rng.randint(1, len(s) - 2)
    return s[:i] + s[i + 1] + s[i] + s[i + 2 :]


def golden_pairs(n: int, seed: int) -> list[dict[str, Any]]:
    """Labeled (profile, record) pairs with scenario tags. ~30% positive."""
    f, rng = _faker(seed), random.Random(seed)
    nick_names = [k for k, v in NICKNAME_TO_GROUPS.items() if len(v) > 1]
    out: list[dict[str, Any]] = []
    for i in range(n):
        p = _person(f, rng, rng.choice(["CA", "NY", "TX"]))
        profile: dict[str, Any] = {
            "names": [{"kind": "legal", "first": p.first, "middle": p.middle, "last": p.last}],
            "addresses": [
                {
                    "street": p.street,
                    "city": p.city,
                    "state": p.state,
                    "zip": p.zip5,
                    "from_year": p.from_year,
                    "to_year": p.to_year,
                }
            ],
            "entities": [p.employer],
        }
        rec: dict[str, Any] = {
            "owner_type": "person",
            "first": p.first,
            "middle": p.middle,
            "last": p.last,
            "street": p.street,
            "city": p.city,
            "state": p.state,
            "zip": p.zip5,
            "holder": p.employer,
            "year": p.to_year + 1,
        }
        positive = rng.random() < 0.30
        tags: list[str] = []
        if positive:
            scen = rng.choice(["exact", "nickname", "typo", "maiden", "zip_only", "holder", "moved"])
            tags.append(scen)
            if scen == "nickname":
                name = rng.choice(nick_names)
                alts = sorted(NICKNAME_TO_GROUPS[name] - {name})
                profile["names"][0]["first"], rec["first"] = name, rng.choice(alts)
            elif scen == "typo":
                rec["last"] = _typo(rng, p.last)
            elif scen == "maiden":
                maiden = f.last_name().upper()
                profile["names"].append({"kind": "former", "first": p.first, "middle": "", "last": maiden})
                rec["last"] = maiden
            elif scen == "zip_only":
                rec["street"] = ""
            elif scen == "holder":
                rec["street"], rec["zip"] = "", ""
            elif scen == "moved":
                rec["street"], rec["zip"], rec["city"] = "", "", ""
            if scen not in ("holder",) and rng.random() < 0.5:
                rec["holder"] = rng.choice(HOLDERS)
        else:
            scen = rng.choice(
                [
                    "diff_first",
                    "common_surname",
                    "diff_person_same_name",
                    "conflicting_middle",
                    "business",
                    "similar_last",
                ]
            )
            tags.append(scen)
            other = _person(f, rng, p.state)
            if scen == "diff_first":
                rec["first"] = other.first if other.first[0] != p.first[0] else "ZEKE"
            elif scen == "common_surname":
                last = rng.choice(COMMON_SURNAMES[:10])
                profile["names"][0]["last"] = last
                rec.update(
                    last=last, street=other.street, city=other.city, zip=other.zip5, holder=other.employer
                )
            elif scen == "diff_person_same_name":
                rec.update(
                    street=other.street,
                    city=other.city,
                    zip=other.zip5,
                    holder="Unrelated Holder Co",
                    state=p.state,
                )
                if rng.random() < 0.5:
                    rec["city"] = ""
            elif scen == "conflicting_middle":
                profile["names"][0]["middle"] = "A"
                rec["middle"] = "Z"
            elif scen == "business":
                rec["owner_type"] = "business"
            elif scen == "similar_last":
                rec["last"] = other.last
        out.append({"id": f"g{i:05d}", "is_match": positive, "tags": tags, "profile": profile, "record": rec})
    return out


def demo_settlements(now: datetime | None = None) -> list[dict[str, Any]]:
    """Fictional settlements for dev/E2E. Companies and URLs are placeholders."""
    now = now or datetime.now(UTC)
    items = []
    products = [
        ("Example Phone", "owned_product"),
        ("Sample Streaming", "used_service"),
        ("Placeholder Bank", "account_holder"),
        ("Acme Widgets", "owned_product"),
    ]
    for i in range(20):
        prod, ctype = products[i % len(products)]
        slug = f"demo-{prod.lower().replace(' ', '-')}-{i:02d}"
        geo = ["US"] if i % 3 else ["CA"] if i % 2 else ["NY"]
        crit = [
            {
                "id": "q1",
                "type": ctype,
                "question": f"Did you use or own {prod} between 2018 and 2022?",
                "required": True,
                "params": {"company": prod, "date_from": "2018-01-01", "date_to": "2022-12-31"},
                "proof_hint": "A receipt or account statement helps if the administrator asks.",
            }
        ]
        if geo != ["US"]:
            crit.append(
                {
                    "id": "q2",
                    "type": "resident_of",
                    "question": f"Did you live in {geo[0]} during that time?",
                    "required": True,
                    "params": {"states": geo},
                }
            )
        items.append(
            {
                "slug": slug,
                "title": f"{prod} Settlement (demo {i:02d})",
                "defendant": f"{prod} Co",
                "administrator": "Demo Claims Administrator",
                "official_url": f"https://example.com/settlements/{slug}",
                "claim_url": f"https://example.com/settlements/{slug}/claim",
                "claim_deadline": (now + timedelta(days=10 + i * 9)).isoformat(),
                "deadline_tz": "America/New_York",
                "fund_total_cents": (i + 1) * 1_000_000_00,
                "payout_estimate_text": "Payments depend on how many people file.",
                "proof_required": ["none", "optional", "required"][i % 3],
                "third_party_policy": "user_must_file",
                "geography": geo,
                "criteria": {"logic": "all", "criteria": crit},
            }
        )
    return items


def main() -> None:
    import argparse

    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=".data/synth")
    ap.add_argument("--rows", type=int, default=5000)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--golden", default="")
    ap.add_argument("--golden-n", type=int, default=2400)
    args = ap.parse_args()
    if args.golden:
        Path(args.golden).parent.mkdir(parents=True, exist_ok=True)
        with open(args.golden, "w") as fh:
            for row in golden_pairs(args.golden_n, args.seed):
                fh.write(json.dumps(row) + "\n")
        print(f"wrote {args.golden}")
        return
    for st in STATES:
        print(write_state_file(st, Path(args.out), args.rows, args.seed))


if __name__ == "__main__":
    main()
