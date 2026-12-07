from hypothesis import given
from hypothesis import strategies as st
from mb_core import normalize as n


def test_fold_strips_diacritics_and_punct():
    assert n.fold("José  Núñez-García, Jr.") == "JOSE NUNEZ-GARCIA JR"
    assert n.fold("O'Brien") == "O'BRIEN"
    assert n.fold("  - ' ") == ""
    assert n.fold(None) == ""


def test_name_key_removes_inner_marks():
    assert n.name_key("O'Brien") == "OBRIEN"
    assert n.name_key("Smith-Jones") == "SMITHJONES"


def test_parse_last_first_middle():
    p = n.parse_person("DOE JANE Q")
    assert (p.first, p.middle, p.last) == ("JANE", "Q", "DOE")
    assert p.first_initial == "J"


def test_parse_comma_and_suffix():
    p = n.parse_person("Doe Jr, John Quincy")
    assert (p.first, p.middle, p.last) == ("JOHN", "QUINCY", "DOE")
    p2 = n.parse_person("DOE JOHN JR")
    assert p2.suffix == "JR" and p2.last == "DOE" and p2.first == "JOHN"


def test_parse_first_last_order_and_single_token():
    p = n.parse_person("Jane Quinn Doe", order="first_last")
    assert (p.first, p.middle, p.last) == ("JANE", "QUINN", "DOE")
    assert n.parse_person("DOE").last == "DOE"
    assert n.parse_person("").last == ""


def test_business_detection_and_norm():
    assert n.is_business("Acme Widgets, Inc.")
    assert n.is_business("First Example Credit Union")
    assert not n.is_business("Jane Doe")
    assert n.business_norm("The Bank of Example, Inc.") == "BANK EXAMPLE"


def test_address_normalization():
    a = n.normalize_address("123 North Main Street Apt 4", "San José", "ca", "94110-1234")
    assert a.street_norm == "123 N MAIN ST"
    assert a.city_norm == "SAN JOSE"
    assert a.state == "CA"
    assert a.zip5 == "94110"
    assert n.zip5("abc") == ""
    assert n.street_norm(None) == ""


def test_phonetic_catches_spelling_variants():
    assert n.phonetic("SMITH") == n.phonetic("SMYTH")
    assert n.phonetic("") == ""


@given(st.text())
def test_fold_is_idempotent(s):
    once = n.fold(s)
    assert n.fold(once) == once


@given(st.text())
def test_fold_output_alphabet(s):
    assert all(c.isascii() and (c.isupper() or c.isdigit() or c in " -'") for c in n.fold(s))
