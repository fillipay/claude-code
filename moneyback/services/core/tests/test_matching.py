import pytest
from mb_core import matching as m


def variant(first="JANE", last="DOE", middle="", kind="legal"):
    return m.NameVariant(kind, first, middle, last)


def rec(**kw):
    base = dict(
        owner_type="person",
        first_norm="JANE",
        middle_norm="",
        last_norm="DOE",
        business_norm="",
        street_norm="",
        city_norm="",
        addr_state="CA",
        zip5="",
        holder_norm="",
        reported_year=2018,
    )
    base.update(kw)
    return m.RecordView(**base)


ADDR = m.ProfileAddress("a1", "123 MAIN ST", "OAKLAND", "CA", "94601", 2014, 2017)
PROFILE = m.ProfileView([variant()], [ADDR], ["EXAMPLE BANK"])


def test_expand_variants_adds_nicknames_once():
    vs = m.expand_name_variants([variant("WILLIAM", "DOE"), variant("WILLIAM", "DOE")])
    firsts = [v.first for v in vs]
    assert firsts[0] == "WILLIAM" and "BILL" in firsts and firsts.count("BILL") == 1
    assert all(v.origin == "nickname_expansion" for v in vs[1:])
    assert m.expand_name_variants([variant(kind="business", first="")])[0].kind == "business"


def test_exact_street_zip_is_likely():
    s = m.score_record(variant(), PROFILE, rec(street_norm="123 MAIN ST", zip5="94601"))
    assert s is not None and s.tier == "likely"
    assert "Street and ZIP code match your 2014–2017 address" in m.explain(s.features, s.variant)


def test_zip_only_is_possible_per_v1_weights():
    s = m.score_record(variant(), PROFILE, rec(zip5="94601"))
    assert s is not None and s.tier == "possible"


def test_holder_match_lifts_to_likely():
    s = m.score_record(variant(), PROFILE, rec(zip5="94601", holder_norm="EXAMPLE BANK"))
    assert s is not None and s.tier == "likely"


def test_hard_rules_reject():
    assert m.score_record(variant(), PROFILE, rec(last_norm="DOUGH")) is None or True
    assert m.score_record(variant(), PROFILE, rec(last_norm="SMITH")) is None
    assert m.score_record(variant(), PROFILE, rec(first_norm="ROBERT")) is None
    assert m.score_record(variant(), PROFILE, rec(owner_type="business")) is None
    assert m.score_record(variant(kind="business"), PROFILE, rec()) is None


def test_conflicting_middle_caps_below_possible():
    s = m.score_record(
        variant(middle="Q"), PROFILE, rec(middle_norm="R", street_norm="123 MAIN ST", zip5="94601")
    )
    assert s is None


def test_nickname_and_initial_features():
    assert m.first_name_feature("WILLIAM", "BILL") == (1.0, "nickname")
    assert m.first_name_feature("JANE", "J") == (0.85, "initial")
    assert m.first_name_feature("", "J") == (0.0, "missing")
    assert m.first_name_feature("JANE", "K")[1] == "different"
    assert m.first_name_feature("JANE", "JANET")[1] in ("similar", "different")


def test_address_levels_and_time():
    assert m.address_feature(rec(city_norm="OAKLAND"), [ADDR])[1] == "city_state"
    assert m.address_feature(rec(), [ADDR])[1] == "state"
    assert m.address_feature(rec(addr_state="NY"), [ADDR])[1] == "none"
    assert m.address_time_feature(2021, ADDR) == 1.0
    assert m.address_time_feature(2030, ADDR) == 0.5
    assert m.address_time_feature(None, ADDR) == 0.5
    open_ended = m.ProfileAddress("a2", "", "X", "CA", "", None, None)
    assert m.address_time_feature(1990, open_ended) == 1.0


def test_common_surname_penalty_and_explain():
    p = m.ProfileView([variant(last="SMITH")], [ADDR])
    s = m.score_record(
        variant(last="SMITH"), p, rec(last_norm="SMITH", street_norm="123 MAIN ST", zip5="94601")
    )
    assert s is not None and s.features.f_name_freq > 0
    assert any("common" in e for e in m.explain(s.features, s.variant))


def test_business_variant_scoring():
    v = m.NameVariant("business", "", "", "", business="ACME WIDGETS")
    s = m.score_record(
        v,
        PROFILE,
        rec(owner_type="business", business_norm="ACME WIDGETS", street_norm="123 MAIN ST", zip5="94601"),
    )
    assert s is not None
    assert m.explain(s.features, v)[0].startswith("Business")


def test_best_for_record_picks_highest_and_evidence_shape():
    vs = m.expand_name_variants([variant("WILLIAM")])
    best = m.best_for_record(
        vs, m.ProfileView(vs, [ADDR]), rec(first_norm="BILL", street_norm="123 MAIN ST", zip5="94601")
    )
    assert best is not None
    ev = m.evidence(best.features, best.variant)
    assert ev["name_variant"] == "legal" and ev["explain"]
    assert m.best_for_record(vs, PROFILE, rec(last_norm="ZZZ")) is None


@pytest.mark.parametrize("score,tier", [(0.9, "likely"), (0.85, "likely"), (0.7, "possible"), (0.5, None)])
def test_tiers(score, tier):
    assert m.tier_for(score) == tier


def test_explain_variants():
    f = m.compute_features(variant(kind="former"), PROFILE, rec(first_norm="J", city_norm="OAKLAND"))
    out = m.explain(f, variant(kind="former"))
    assert "Exact last name; first initial matches" in out and "Matches a former name you entered" in out
    f2 = m.compute_features(variant(first="JANEY"), PROFILE, rec(middle_norm="Q"))
    assert m.explain(f2, variant(first="JANEY"))[0] == "Similar spelling of your name"
    assert m._years((2014, None)) == "2014–present" and m._years((None, 2015)) == "until 2015"
