import pytest
from mb_core import access as a

VERIFIED_PLUS = a.Viewer("verified", "Jane Q Doe", "plus", False)
VERIFIED_FREE = a.Viewer("verified", "Jane Doe", "free", False)


def mi(kind="legal", first="JANE", last="DOE", former_verified=False, unlocked=False, status="active"):
    return a.MatchAccessInput(kind, first, last, former_verified, unlocked, status)


def test_plus_verified_legal_unlocks():
    assert a.decide(VERIFIED_PLUS, mi()).unlocked


def test_nickname_of_verified_name_unlocks():
    d = a.decide(a.Viewer("verified", "William Doe", "plus", False), mi(kind="legal", first="BILL"))
    assert d.unlocked


def test_free_user_can_spend_free_claim_once():
    d = a.decide(VERIFIED_FREE, mi())
    assert not d.unlocked and d.can_unlock_with_free_claim
    used = a.Viewer("verified", "Jane Doe", "free", True)
    assert not a.decide(used, mi()).can_unlock_with_free_claim
    assert a.decide(used, mi(unlocked=True)).unlocked


@pytest.mark.parametrize(
    "viewer,match,reason",
    [
        (a.Viewer("none", None, "plus", False), mi(), "idv_required"),
        (VERIFIED_PLUS, mi(first="JOHN", last="ROE"), "idv_name_mismatch"),
        (VERIFIED_PLUS, mi(kind="former", last="SMITH"), "name_needs_support_review"),
        (VERIFIED_PLUS, mi(kind="business"), "business_not_supported"),
        (VERIFIED_PLUS, mi(status="gone"), "match_not_active"),
    ],
)
def test_locked_reasons(viewer, match, reason):
    d = a.decide(viewer, match)
    assert not d.unlocked and d.reason == reason


def test_adr_0001_former_name_attack_is_blocked():
    """A verified 'Jane Doe' adds 'John Roe' as a former name; Roe's records stay locked."""
    assert not a.decide(VERIFIED_PLUS, mi(kind="former", first="JOHN", last="ROE")).unlocked
    assert a.decide(
        VERIFIED_PLUS, mi(kind="former", first="JANE", last="SMITH", former_verified=True)
    ).unlocked


def test_idv_name_matches_edge_cases():
    assert not a.idv_name_matches(None, "JANE", "DOE")
    assert not a.idv_name_matches("Doe", "JANE", "")


def test_value_display_and_bands():
    assert a.value_display(12345, None, exact=True) == "$123.45"
    assert a.value_display(12345, None, exact=False) == "$100–$500"
    assert a.value_display(None, "Over $100", exact=False) == "Over $100"
    assert a.value_display(None, None, exact=True) == "Amount not listed"
    assert a.band_for(10_000_000) == "Over $5,000"
    assert a.band_for(-1) == "Amount not listed"


def test_at_least_total_uses_lower_bounds():
    assert a.band_lower_bound_cents("Over $100") == 10_000
    assert a.band_lower_bound_cents("$50–$100") == 5_000
    assert a.band_lower_bound_cents("Under $50") == 0
    assert a.band_lower_bound_cents("n/a") == 0
    assert a.band_lower_bound_cents(None) == 0
    assert a.at_least_total_cents([(1000, None), (None, "Over $100"), (None, None)]) == 11_000
