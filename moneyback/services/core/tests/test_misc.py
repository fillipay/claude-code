import json
import logging

import pytest
from mb_core import copy_rules, crypto
from mb_core.db import partitions as p
from mb_core.logging import AllowlistJsonFormatter
from mb_core.reference_data import are_nickname_equivalent, surname_frequency_penalty
from mb_core.storage import LocalStorage


def test_banned_phrases():
    assert copy_rules.find_banned("This is FREE MONEY, guaranteed!") == ["free money", "guaranteed"]
    assert copy_rules.find_banned(copy_rules.free_claim_disclosure("CA")) == []
    assert "state of CA" in copy_rules.free_claim_disclosure("CA")


def test_keyed_hash_differs_by_key():
    assert crypto.keyed_hash("a", "1.2.3.4") != crypto.keyed_hash("b", "1.2.3.4")
    assert len(crypto.sha256_hex(b"x")) == 64 and len(crypto.new_token()) > 30


def test_partition_names_validated():
    assert p.partition_name("CA_SCO") == "property_records_ca_sco"
    with pytest.raises(ValueError):
        p.partition_name("CA_SCO; DROP TABLE users")
    assert any("ATTACH" in s for s in p.swap_sql("CA_SCO", has_current=True))
    assert not any("DETACH" in s for s in p.swap_sql("CA_SCO", has_current=False))
    assert any("CHECK (source_code = 'CA_SCO')" in s for s in p.create_staging_sql("CA_SCO"))
    assert len(p.rollback_sql("CA_SCO")) == 4 and p.staging_index_sql("CA_SCO")


def test_logging_allowlist_drops_pii():
    rec = logging.LogRecord("x", logging.INFO, "f", 1, "hello", None, None)
    rec.fields = {"route": "/v1/me", "email": "user@example.com"}
    out = json.loads(AllowlistJsonFormatter().format(rec))
    assert out["route"] == "/v1/me" and "email" not in out and out["dropped_fields"] == ["email"]


def test_reference_data():
    assert are_nickname_equivalent("BOB", "ROBERT")
    assert not are_nickname_equivalent("", "ROBERT")
    assert surname_frequency_penalty("SMITH") == 0.10
    assert surname_frequency_penalty("THOMPSON") == 0.07
    assert surname_frequency_penalty("ROBERTS") == 0.05
    assert surname_frequency_penalty("ZZYZX") == 0.0


def test_local_storage(tmp_path):
    s = LocalStorage(str(tmp_path))
    s.put("mb-raw", "a/b.csv", b"1")
    s.put("mb-raw", "a/b.csv", b"2")  # immutable
    assert s.get("mb-raw", "a/b.csv") == b"1" and s.exists("mb-raw", "a/b.csv")
    s.delete("mb-raw", "a/b.csv")
    assert not s.exists("mb-raw", "a/b.csv")
    with pytest.raises(ValueError):
        s.put("mb-uploads", "../../etc/x", b"")
