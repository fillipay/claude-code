from __future__ import annotations

from mb_core import normalize as n
from mb_core.db.models import Profile, ProfileAddress, ProfileEntity, ProfileName

from mb_api.schemas import AddressIn, EntityIn, NameIn


def apply_name(pn: ProfileName, body: NameIn) -> None:
    before = (pn.kind, pn.first_norm, pn.last_norm, pn.business_norm)
    _apply_name(pn, body)
    # Support verification (ADR-0001) attests to one exact former name. Any change to it, or to
    # its kind, voids the attestation; otherwise a verified row could be renamed to anyone.
    if pn.kind != "former" or (pn.kind, pn.first_norm, pn.last_norm, pn.business_norm) != before:
        pn.former_verified = False


def _apply_name(pn: ProfileName, body: NameIn) -> None:
    pn.kind = body.kind
    pn.first_name, pn.middle_name, pn.last_name, pn.suffix = (
        body.first_name,
        body.middle_name,
        body.last_name,
        body.suffix,
    )
    if body.kind == "business":
        pn.business_norm = n.business_norm(body.last_name)
        pn.first_norm = pn.middle_norm = pn.first_initial = pn.last_phonetic = None
        pn.last_norm = n.name_key(body.last_name)
        return
    pn.first_norm = n.name_key(body.first_name) or None
    pn.middle_norm = n.name_key(body.middle_name) or None
    pn.last_norm = n.name_key(body.last_name)
    pn.first_initial = (pn.first_norm or "")[:1] or None
    pn.last_phonetic = n.phonetic(pn.last_norm)
    pn.business_norm = None


def apply_address(a: ProfileAddress, body: AddressIn) -> None:
    a.line1, a.line2, a.city, a.state, a.postal_code = (
        body.line1,
        body.line2,
        body.city,
        body.state,
        body.postal_code,
    )
    a.from_year, a.to_year = body.from_year, body.to_year
    norm = n.normalize_address(body.line1, body.city, body.state, body.postal_code)
    a.street_norm, a.city_norm, a.zip5 = norm.street_norm or None, norm.city_norm, norm.zip5 or None


def apply_entity(e: ProfileEntity, body: EntityIn) -> None:
    e.kind, e.name, e.from_year, e.to_year = body.kind, body.name, body.from_year, body.to_year
    e.name_norm = n.business_norm(body.name)


def completeness(p: Profile) -> int:
    score = 0
    if any(x.kind == "legal" for x in p.names):
        score += 30
    if any(x.kind in ("former", "nickname") for x in p.names):
        score += 10
    if p.addresses:
        score += 20
        if any(a.line1 for a in p.addresses):
            score += 10
        if len(p.addresses) > 1:
            score += 5
    if p.birth_year:
        score += 5
    if p.entities:
        score += 20
    return min(score, 100)


def is_complete(p: Profile) -> bool:
    """Onboarding minimum: legal name + ≥1 address (§13.2)."""
    return any(x.kind == "legal" for x in p.names) and bool(p.addresses)
