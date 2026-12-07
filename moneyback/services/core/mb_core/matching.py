"""Matching engine scoring (BLUEPRINT §9). Pure: callers do the blocking SQL.

Deterministic and explainable: every stored match carries the features that produced
it, and `explain()` builds user-facing strings from those features (never from an LLM).
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from typing import Any, Literal

from rapidfuzz.distance import JaroWinkler

from mb_core import normalize as n
from mb_core.reference_data import are_nickname_equivalent, nickname_equivalents, surname_frequency_penalty

MATCHER_VERSION = "1.0.0"
DORMANCY_WINDOW_YEARS = 5
LIKELY_THRESHOLD = 0.85
POSSIBLE_THRESHOLD = 0.65
CANDIDATE_CAP = 5000

Tier = Literal["likely", "possible"]
NameKind = Literal["legal", "former", "nickname", "business"]


@dataclass(frozen=True, slots=True)
class NameVariant:
    kind: NameKind
    first: str
    middle: str
    last: str
    origin: Literal["entered", "nickname_expansion"] = "entered"
    business: str = ""

    @property
    def first_initial(self) -> str:
        return self.first[:1]

    @property
    def last_phonetic(self) -> str:
        return n.phonetic(self.last)


@dataclass(frozen=True, slots=True)
class ProfileAddress:
    id: str
    street_norm: str
    city_norm: str
    state: str
    zip5: str
    from_year: int | None
    to_year: int | None


@dataclass(frozen=True, slots=True)
class ProfileView:
    names: Sequence[NameVariant]
    addresses: Sequence[ProfileAddress]
    entity_names: Sequence[str] = field(default_factory=tuple)


@dataclass(frozen=True, slots=True)
class RecordView:
    owner_type: Literal["person", "business", "unknown"]
    first_norm: str
    middle_norm: str
    last_norm: str
    business_norm: str
    street_norm: str
    city_norm: str
    addr_state: str
    zip5: str
    holder_norm: str
    reported_year: int | None


@dataclass(frozen=True, slots=True)
class Features:
    f_last: float
    f_first: float
    f_middle: float
    f_addr: float
    addr_matched: str
    profile_address_id: str | None
    address_years: tuple[int | None, int | None]
    f_addr_time: float
    f_holder: float
    f_name_freq: float
    first_relation: str


@dataclass(frozen=True, slots=True)
class Scored:
    score: float
    tier: Tier
    features: Features
    variant: NameVariant


def expand_name_variants(names: Iterable[NameVariant]) -> list[NameVariant]:
    """Entered names plus nickname expansions (deduplicated, entered first)."""
    out: list[NameVariant] = []
    seen: set[tuple[str, str, str]] = set()
    entered = list(names)
    for v in entered:
        key = (v.kind, v.first, v.last)
        if key not in seen:
            seen.add(key)
            out.append(v)
    for v in entered:
        if v.kind == "business" or not v.first:
            continue
        for alt in sorted(nickname_equivalents(v.first)):
            key = (v.kind, alt, v.last)
            if key not in seen:
                seen.add(key)
                out.append(NameVariant(v.kind, alt, v.middle, v.last, "nickname_expansion"))
    return out


def jw(a: str, b: str) -> float:
    if not a or not b:
        return 0.0
    return float(JaroWinkler.similarity(a, b))


def first_name_feature(profile_first: str, record_first: str) -> tuple[float, str]:
    if not profile_first or not record_first:
        return 0.0, "missing"
    if profile_first == record_first:
        return 1.0, "exact"
    if are_nickname_equivalent(profile_first, record_first):
        return 1.0, "nickname"
    sim = jw(profile_first, record_first)
    if len(record_first) == 1 or len(profile_first) == 1:
        initial = 0.85 if profile_first[0] == record_first[0] else 0.0
        return max(sim, initial), "initial" if initial else "different"
    return sim, "similar" if sim >= 0.9 else "different"


def middle_feature(profile_middle: str, record_middle: str) -> float:
    if not profile_middle or not record_middle:
        return 0.5
    return 1.0 if profile_middle[0] == record_middle[0] else 0.0


def address_feature(
    rec: RecordView, addresses: Sequence[ProfileAddress]
) -> tuple[float, str, ProfileAddress | None]:
    best: tuple[float, str, ProfileAddress | None] = (0.0, "none", None)
    for a in addresses:
        if (
            rec.street_norm
            and a.street_norm
            and rec.zip5
            and rec.street_norm == a.street_norm
            and rec.zip5 == a.zip5
        ):
            cand: tuple[float, str, ProfileAddress | None] = (1.0, "street_zip5", a)
        elif rec.zip5 and rec.zip5 == a.zip5:
            cand = (0.8, "zip5", a)
        elif rec.city_norm and rec.city_norm == a.city_norm and rec.addr_state == a.state:
            cand = (0.6, "city_state", a)
        elif rec.addr_state and rec.addr_state == a.state:
            cand = (0.3, "state", a)
        else:
            continue
        if cand[0] > best[0]:
            best = cand
    return best


def address_time_feature(reported_year: int | None, addr: ProfileAddress | None) -> float:
    if reported_year is None or addr is None:
        return 0.5
    start = addr.from_year
    end = addr.to_year
    lo = start if start is not None else -10_000
    hi = (end if end is not None else 10_000) + DORMANCY_WINDOW_YEARS
    return 1.0 if lo <= reported_year <= hi else 0.5


def holder_feature(holder_norm: str, entity_names: Sequence[str]) -> float:
    if not holder_norm:
        return 0.0
    for e in entity_names:
        if e and jw(holder_norm, e) >= 0.85:
            return 1.0
    return 0.0


def compute_features(v: NameVariant, profile: ProfileView, rec: RecordView) -> Features:
    if v.kind == "business":
        f_last = jw(v.business, rec.business_norm)
        f_first, rel = 1.0, "business"
        f_middle = 0.5
    else:
        f_last = jw(v.last, rec.last_norm)
        f_first, rel = first_name_feature(v.first, rec.first_norm)
        f_middle = middle_feature(v.middle, rec.middle_norm)
    f_addr, matched, addr = address_feature(rec, profile.addresses)
    return Features(
        f_last=round(f_last, 4),
        f_first=round(f_first, 4),
        f_middle=f_middle,
        f_addr=f_addr,
        addr_matched=matched,
        profile_address_id=addr.id if addr else None,
        address_years=(addr.from_year, addr.to_year) if addr else (None, None),
        f_addr_time=address_time_feature(rec.reported_year, addr),
        f_holder=holder_feature(rec.holder_norm, profile.entity_names),
        f_name_freq=0.0 if v.kind == "business" else surname_frequency_penalty(rec.last_norm),
        first_relation=rel,
    )


def fails_hard_rules(f: Features, v: NameVariant, rec: RecordView) -> bool:
    if f.f_last < 0.85 or f.f_first < 0.70:
        return True
    if rec.owner_type == "business" and v.kind != "business":
        return True
    return rec.owner_type == "person" and v.kind == "business"


def weighted_score(f: Features) -> float:
    base = (
        0.30 * f.f_last
        + 0.25 * f.f_first
        + 0.05 * f.f_middle
        + 0.25 * f.f_addr
        + 0.05 * f.f_addr_time
        + 0.10 * f.f_holder
    )
    score = min(max(base - f.f_name_freq, 0.0), 1.0)
    if f.f_middle == 0.0:
        score = min(score, 0.60)
    return round(score, 3)


def tier_for(score: float) -> Tier | None:
    if score >= LIKELY_THRESHOLD:
        return "likely"
    if score >= POSSIBLE_THRESHOLD:
        return "possible"
    return None


def score_record(v: NameVariant, profile: ProfileView, rec: RecordView) -> Scored | None:
    f = compute_features(v, profile, rec)
    if fails_hard_rules(f, v, rec):
        return None
    s = weighted_score(f)
    t = tier_for(s)
    if t is None:
        return None
    return Scored(s, t, f, v)


def best_for_record(variants: Sequence[NameVariant], profile: ProfileView, rec: RecordView) -> Scored | None:
    best: Scored | None = None
    for v in variants:
        s = score_record(v, profile, rec)
        if s is not None and (best is None or s.score > best.score):
            best = s
    return best


def _years(y: tuple[int | None, int | None]) -> str:
    a, b = y
    if a and b:
        return f"{a}–{b}"
    if a:
        return f"{a}–present"
    if b:
        return f"until {b}"
    return ""


def explain(f: Features, v: NameVariant) -> list[str]:
    out: list[str] = []
    if v.kind == "business":
        out.append("Business name matches one you entered")
    else:
        if f.f_last == 1.0 and f.first_relation == "exact":
            out.append("Exact last and first name")
        elif f.f_last == 1.0 and f.first_relation == "nickname":
            out.append("Exact last name; first name is a common nickname of yours")
        elif f.f_last == 1.0 and f.first_relation == "initial":
            out.append("Exact last name; first initial matches")
        else:
            out.append("Similar spelling of your name")
        if v.kind == "former":
            out.append("Matches a former name you entered")
        if f.f_middle == 1.0:
            out.append("Middle initial matches")
    years = _years(f.address_years)
    suffix = f" your {years} address" if years else " a past address"
    labels = {
        "street_zip5": f"Street and ZIP code match{suffix}",
        "zip5": f"ZIP code matches{suffix}",
        "city_state": f"City and state match{suffix}",
        "state": "Same state as an address you entered",
    }
    if f.addr_matched in labels:
        out.append(labels[f.addr_matched])
    if f.f_holder == 1.0:
        out.append("Reported by a company you listed")
    if f.f_name_freq > 0:
        out.append("Your last name is common, so this is less certain")
    return out


def evidence(f: Features, v: NameVariant) -> dict[str, Any]:
    return {
        "name_variant": v.kind,
        "name_origin": v.origin,
        "variant_first": v.first,
        "variant_last": v.last if v.kind != "business" else v.business,
        "f_last": f.f_last,
        "f_first": f.f_first,
        "f_middle": f.f_middle,
        "f_addr": f.f_addr,
        "addr_matched": f.addr_matched,
        "profile_address_id": f.profile_address_id,
        "f_addr_time": f.f_addr_time,
        "f_holder": f.f_holder,
        "f_name_freq": f.f_name_freq,
        "explain": explain(f, v),
    }
