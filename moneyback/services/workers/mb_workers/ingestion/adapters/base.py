"""SourceAdapter protocol and a CSV base implementation (BLUEPRINT §7.3)."""

from __future__ import annotations

import csv
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, ClassVar, Literal

from mb_core import normalize as n

RawRow = dict[str, str]
CANONICAL_TYPES: frozenset[str] = frozenset(
    {
        "bank_account",
        "uncashed_check",
        "payroll",
        "securities",
        "dividends",
        "insurance",
        "utility_deposit",
        "refund_credit",
        "safe_deposit_box",
        "gift_card",
        "court_deposit",
        "estate",
        "other",
    }
)


@dataclass(frozen=True, slots=True)
class ColumnContract:
    required: frozenset[str]
    optional: frozenset[str] = frozenset()

    def drift(self, header: list[str]) -> dict[str, list[str]]:
        cols = set(header)
        missing = sorted(self.required - cols)
        unknown = sorted(cols - self.required - self.optional)
        return {"missing": missing, "unknown": unknown}


@dataclass(slots=True)
class PropertyRecordIn:
    state: str
    source_code: str
    source_property_id: str
    owner_type: Literal["person", "business", "unknown"]
    owner_raw: str
    first_norm: str = ""
    middle_norm: str = ""
    last_norm: str = ""
    business_norm: str = ""
    first_initial: str = ""
    last_phonetic: str = ""
    co_owner_raw: str = ""
    street_norm: str = ""
    city_norm: str = ""
    addr_state: str = ""
    zip5: str = ""
    holder_name: str = ""
    holder_norm: str = ""
    property_type: str = "other"
    amount_cents: int | None = None
    amount_band: str | None = None
    reported_year: int | None = None
    record_url: str | None = None


@dataclass(frozen=True, slots=True)
class Reject:
    reason: str
    row_number: int = 0
    detail: dict[str, Any] = field(default_factory=dict)


def parse_amount_cents(text: str | None) -> int | None:
    if text is None:
        return None
    t = text.strip().replace("$", "").replace(",", "")
    if not t:
        return None
    try:
        value = round(float(t) * 100)
    except ValueError:
        return None
    return value if value >= 0 else -1


def parse_year(text: str | None) -> int | None:
    if not text:
        return None
    t = text.strip()[:4]
    return int(t) if t.isdigit() and 1900 <= int(t) <= 2100 else None


class CsvAdapter:
    """Base for CSV sources. Subclasses set the class vars and `map_row`."""

    source_code: ClassVar[str]
    state: ClassVar[str]
    name_order: ClassVar[Literal["last_first", "first_last"]] = "last_first"
    delimiter: ClassVar[str] = ","
    contract: ClassVar[ColumnContract]
    property_type_map: ClassVar[dict[str, str]] = {}
    record_url_template: ClassVar[str | None] = None

    def column_contract(self) -> ColumnContract:
        return self.contract

    def header(self, path: Path) -> list[str]:
        with path.open(newline="", encoding="utf-8-sig") as fh:
            return [h.strip() for h in next(csv.reader(fh, delimiter=self.delimiter))]

    def parse(self, path: Path) -> Iterator[RawRow]:
        """Streaming: one row in memory at a time (file sizes reach 10M+ rows)."""
        with path.open(newline="", encoding="utf-8-sig") as fh:
            reader = csv.DictReader(fh, delimiter=self.delimiter)
            for row in reader:
                yield {(k or "").strip(): (v or "").strip() for k, v in row.items()}

    def map_property_type(self, code: str) -> str:
        code = code.strip().upper()
        if code in self.property_type_map:
            return self.property_type_map[code]
        prefix = code[:2]
        return self.property_type_map.get(prefix, "other")

    def build(
        self,
        *,
        pid: str,
        owner: str,
        street: str,
        city: str,
        st: str,
        postal: str,
        holder: str,
        ptype: str,
        amount: str | None,
        band: str | None,
        year: str | None,
        co_owner: str = "",
    ) -> PropertyRecordIn | Reject:
        if not pid:
            return Reject("missing_property_id")
        if not owner:
            return Reject("missing_owner")
        cents = parse_amount_cents(amount)
        if cents == -1:
            return Reject("negative_amount")
        addr = n.normalize_address(street, city, st, postal)
        rec = PropertyRecordIn(
            state=self.state,
            source_code=self.source_code,
            source_property_id=pid,
            owner_type="unknown",
            owner_raw=owner,
            co_owner_raw=co_owner,
            street_norm=addr.street_norm,
            city_norm=addr.city_norm,
            addr_state=addr.state,
            zip5=addr.zip5,
            holder_name=holder,
            holder_norm=n.business_norm(holder),
            property_type=self.map_property_type(ptype),
            amount_cents=cents,
            amount_band=(band or None) if cents is None else None,
            reported_year=parse_year(year),
            record_url=self.record_url_template.format(pid=pid) if self.record_url_template else None,
        )
        if n.is_business(owner):
            rec.owner_type = "business"
            rec.business_norm = n.business_norm(owner)
        else:
            p = n.parse_person(owner, self.name_order)
            if not p.last:
                return Reject("unparseable_owner")
            rec.owner_type = "person"
            rec.first_norm, rec.middle_norm, rec.last_norm = p.first, p.middle, p.last
            rec.first_initial = p.first_initial
            rec.last_phonetic = n.phonetic(p.last)
        return rec
