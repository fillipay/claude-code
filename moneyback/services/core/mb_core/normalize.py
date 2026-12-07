"""Shared normalization used by ingestion AND profiles (BLUEPRINT §9.2).

Pure functions, no I/O. Both sides of a match must go through the same code so
that blocking keys line up.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

import jellyfish
import usaddress

BUSINESS_MARKERS: frozenset[str] = frozenset(
    {
        "INC",
        "INCORPORATED",
        "LLC",
        "L L C",
        "CORP",
        "CORPORATION",
        "CO",
        "COMPANY",
        "LTD",
        "LIMITED",
        "TRUST",
        "ESTATE",
        "BANK",
        "CHURCH",
        "LP",
        "LLP",
        "PC",
        "PLLC",
        "ASSOC",
        "ASSOCIATION",
        "FOUNDATION",
        "UNIVERSITY",
        "HOSPITAL",
        "DEPT",
        "SERVICES",
        "GROUP",
        "HOLDINGS",
        "PARTNERS",
        "INSURANCE",
        "CREDIT UNION",
        "FUND",
    }
)
BUSINESS_STOPWORDS: frozenset[str] = frozenset({"THE", "OF", "AND", "A", "AN"})
LEGAL_SUFFIXES: frozenset[str] = frozenset(
    {
        "INC",
        "INCORPORATED",
        "LLC",
        "CORP",
        "CORPORATION",
        "CO",
        "COMPANY",
        "LTD",
        "LIMITED",
        "LP",
        "LLP",
        "PC",
        "PLLC",
    }
)
NAME_SUFFIXES: frozenset[str] = frozenset({"JR", "SR", "II", "III", "IV", "V"})

STREET_SUFFIXES: dict[str, str] = {
    "STREET": "ST",
    "AVENUE": "AVE",
    "AV": "AVE",
    "BOULEVARD": "BLVD",
    "DRIVE": "DR",
    "ROAD": "RD",
    "LANE": "LN",
    "COURT": "CT",
    "PLACE": "PL",
    "TERRACE": "TER",
    "CIRCLE": "CIR",
    "PARKWAY": "PKWY",
    "HIGHWAY": "HWY",
    "SQUARE": "SQ",
    "TRAIL": "TRL",
    "WAY": "WAY",
}
DIRECTIONALS: dict[str, str] = {
    "NORTH": "N",
    "SOUTH": "S",
    "EAST": "E",
    "WEST": "W",
    "NORTHEAST": "NE",
    "NORTHWEST": "NW",
    "SOUTHEAST": "SE",
    "SOUTHWEST": "SW",
}

_PUNCT_RE = re.compile(r"[^A-Z0-9\-' ]+")
_INNER_RE = re.compile(r"(?<![A-Z])['\-]|['\-](?![A-Z])")
_WS_RE = re.compile(r"\s+")
_ZIP_RE = re.compile(r"^\s*(\d{5})")


def fold(text: str | None) -> str:
    """NFKD → strip diacritics → uppercase → keep inner hyphens/apostrophes → collapse ws."""
    if not text:
        return ""
    decomposed = unicodedata.normalize("NFKD", text)
    ascii_only = "".join(c for c in decomposed if not unicodedata.combining(c))
    up = ascii_only.upper().replace(",", " ").replace(".", " ")
    cleaned = _PUNCT_RE.sub(" ", up)
    cleaned = _INNER_RE.sub(" ", cleaned)
    return _WS_RE.sub(" ", cleaned).strip()


def name_key(text: str | None) -> str:
    """Comparison key for a single name token: folded, apostrophes/hyphens/spaces removed."""
    return fold(text).replace("'", "").replace("-", "").replace(" ", "")


def phonetic(last_norm: str) -> str:
    """Double-Metaphone-style primary code. jellyfish ships Metaphone; we use it as primary."""
    if not last_norm:
        return ""
    return str(jellyfish.metaphone(last_norm))[:8]


def is_business(owner: str) -> bool:
    folded = fold(owner)
    tokens = set(folded.split())
    if tokens & BUSINESS_MARKERS:
        return True
    return any(" " in m and m in folded for m in BUSINESS_MARKERS)


def business_norm(name: str | None) -> str:
    tokens = [t for t in fold(name).replace("'", "").split() if t not in BUSINESS_STOPWORDS]
    while tokens and tokens[-1] in LEGAL_SUFFIXES:
        tokens.pop()
    return " ".join(tokens)


@dataclass(frozen=True, slots=True)
class PersonName:
    first: str
    middle: str
    last: str
    suffix: str

    @property
    def first_initial(self) -> str:
        return self.first[:1]


def parse_person(raw: str, order: str = "last_first") -> PersonName:
    """Parse an owner string.

    order: 'last_first' (LAST FIRST MIDDLE or LAST, FIRST MIDDLE) or 'first_last'.
    A comma always forces LAST, FIRST.
    """
    has_comma = "," in raw
    folded = fold(raw)
    tokens = folded.split()
    suffix = ""
    kept: list[str] = []
    for t in tokens:
        if t in NAME_SUFFIXES and not suffix and kept:
            suffix = t
        else:
            kept.append(t)
    if not kept:
        return PersonName("", "", "", suffix)
    if has_comma:
        last_part, _, rest = raw.partition(",")
        last_tokens = [t for t in fold(last_part).split() if t not in NAME_SUFFIXES]
        rest_tokens = [t for t in fold(rest).split() if t not in NAME_SUFFIXES]
        last = name_key(" ".join(last_tokens))
        first = name_key(rest_tokens[0]) if rest_tokens else ""
        middle = name_key(" ".join(rest_tokens[1:]))
        return PersonName(first, middle, last, suffix)
    if len(kept) == 1:
        return PersonName("", "", name_key(kept[0]), suffix)
    if order == "first_last":
        return PersonName(name_key(kept[0]), name_key(" ".join(kept[1:-1])), name_key(kept[-1]), suffix)
    return PersonName(name_key(kept[1]), name_key(" ".join(kept[2:])), name_key(kept[0]), suffix)


@dataclass(frozen=True, slots=True)
class NormAddress:
    street_norm: str
    city_norm: str
    state: str
    zip5: str


def zip5(postal: str | None) -> str:
    if not postal:
        return ""
    m = _ZIP_RE.match(postal)
    return m.group(1) if m else ""


def street_norm(line1: str | None) -> str:
    """Standardize a street line: suffixes/directionals abbreviated, unit removed."""
    if not line1:
        return ""
    folded = fold(line1)
    try:
        tagged, _ = usaddress.tag(folded)
        parts = [
            str(v)
            for k, v in tagged.items()
            if k
            in {
                "AddressNumber",
                "StreetNamePreDirectional",
                "StreetName",
                "StreetNamePostType",
                "StreetNamePostDirectional",
                "StreetNamePreType",
            }
        ]
        tokens = " ".join(parts).split() if parts else folded.split()
    except usaddress.RepeatedLabelError:
        tokens = folded.split()
    out = [STREET_SUFFIXES.get(t, DIRECTIONALS.get(t, t)) for t in tokens]
    return " ".join(out)


def normalize_address(
    line1: str | None, city: str | None, state: str | None, postal: str | None
) -> NormAddress:
    return NormAddress(street_norm(line1), fold(city), fold(state)[:2], zip5(postal))
