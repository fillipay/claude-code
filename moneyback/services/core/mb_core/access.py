"""Who may see full record detail (BLUEPRINT BR2/BR3, amended by ADR-0001).

ADR-0001 closes the BR3 hole found in review: BR3 only required the verified ID name
to match *some* profile name, so a verified user could add someone else's name as a
'former' name and unlock that person's records. Now a match unlocks only if the
match was produced by a name variant that is itself identity-bound:

* the variant is a `legal` name (or nickname expansion of it) AND the verified ID name
  fuzzy-matches that legal name; or
* the variant is a `former` name that support has verified (`former_verified=True`).

Business-name matches never unlock in v1 (no proof-of-authority flow yet).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal

from mb_core import normalize as n
from mb_core.matching import jw
from mb_core.reference_data import are_nickname_equivalent

LockReason = Literal[
    "idv_required",
    "plan_required",
    "idv_name_mismatch",
    "name_needs_support_review",
    "business_not_supported",
    "match_not_active",
]


@dataclass(frozen=True, slots=True)
class Viewer:
    idv_status: str
    idv_verified_name: str | None
    plan: str
    free_full_claim_used: bool


@dataclass(frozen=True, slots=True)
class MatchAccessInput:
    name_variant_kind: str
    variant_first: str
    variant_last: str
    former_verified: bool
    already_unlocked: bool
    status: str


@dataclass(frozen=True, slots=True)
class AccessDecision:
    unlocked: bool
    can_unlock_with_free_claim: bool
    reason: LockReason | None


def idv_name_matches(verified_name: str | None, first: str, last: str) -> bool:
    """BR3: JW ≥ 0.90 on last name AND (first name JW ≥ 0.90 or nickname-equivalent)."""
    if not verified_name:
        return False
    p = n.parse_person(verified_name, order="first_last")
    if not p.last or not last:
        return False
    if jw(p.last, last) < 0.90:
        return False
    return jw(p.first, first) >= 0.90 or are_nickname_equivalent(p.first, first)


def decide(viewer: Viewer, m: MatchAccessInput) -> AccessDecision:
    if m.status != "active":
        return AccessDecision(False, False, "match_not_active")
    if m.name_variant_kind == "business":
        return AccessDecision(False, False, "business_not_supported")
    if viewer.idv_status != "verified":
        return AccessDecision(False, False, "idv_required")
    if m.name_variant_kind == "former" and not m.former_verified:
        return AccessDecision(False, False, "name_needs_support_review")
    if m.name_variant_kind in ("legal", "nickname") and not idv_name_matches(
        viewer.idv_verified_name, m.variant_first, m.variant_last
    ):
        return AccessDecision(False, False, "idv_name_mismatch")
    if viewer.plan in ("plus", "family") or m.already_unlocked:
        return AccessDecision(True, False, None)
    if not viewer.free_full_claim_used:
        return AccessDecision(False, True, "plan_required")
    return AccessDecision(False, False, "plan_required")


def value_display(amount_cents: int | None, amount_band: str | None, *, exact: bool) -> str:
    """§7.5: exact if present (and allowed), band otherwise, 'Amount not listed' if neither."""
    if amount_cents is not None:
        if exact:
            return f"${amount_cents / 100:,.2f}"
        return band_for(amount_cents)
    if amount_band:
        return amount_band
    return "Amount not listed"


_BANDS: tuple[tuple[int, int | None, str], ...] = (
    (0, 5_000, "Under $50"),
    (5_000, 10_000, "$50–$100"),
    (10_000, 50_000, "$100–$500"),
    (50_000, 100_000, "$500–$1,000"),
    (100_000, 500_000, "$1,000–$5,000"),
    (500_000, None, "Over $5,000"),
)


def band_for(amount_cents: int) -> str:
    for lo, hi, label in _BANDS:
        if amount_cents >= lo and (hi is None or amount_cents < hi):
            return label
    return "Amount not listed"


def band_lower_bound_cents(band: str | None) -> int:
    """Lower bound of a published band like 'Over $100' or '$50–$100' (BR6)."""
    if not band:
        return 0
    nums = re.findall(r"\$?([\d,]+(?:\.\d{2})?)", band)
    if not nums:
        return 0
    if band.strip().upper().startswith("UNDER"):
        return 0
    return round(float(nums[0].replace(",", "")) * 100)


def at_least_total_cents(items: list[tuple[int | None, str | None]]) -> int:
    """BR6: exact amounts + lower bounds of bands only."""
    total = 0
    for cents, band in items:
        if cents is not None:
            total += cents
        else:
            total += band_lower_bound_cents(band)
    return total
