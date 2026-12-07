import json

from tools import pii_guard
from tools.synth import generate as synth


def test_pii_guard_patterns():
    assert pii_guard.scan_text("ssn 123-45-6789")  # pii-guard: allow
    assert pii_guard.scan_text("mail someone@gmail.test")  # pii-guard: allow
    assert not pii_guard.scan_text("demo@example.com and (555) 555-0123")
    assert pii_guard.scan_text("call 415-867-5309")  # pii-guard: allow
    assert not pii_guard.scan_text("id 000-00-0000")


def test_repo_is_pii_clean():
    assert pii_guard.main() == 0


def test_copy_lint_clean():
    from tools import copy_lint

    assert copy_lint.main() == 0


def test_synth_is_deterministic(tmp_path):
    a = synth.write_state_file("CA", tmp_path / "a", 50, 1).read_text()
    b = synth.write_state_file("CA", tmp_path / "b", 50, 1).read_text()
    assert a == b and "CA-DEMO-0001" in a
    pairs = synth.golden_pairs(200, 3)
    assert 0.2 < sum(p["is_match"] for p in pairs) / 200 < 0.4
    assert json.dumps(pairs) == json.dumps(synth.golden_pairs(200, 3))
    assert len(synth.demo_settlements()) == 20


def test_golden_eval_gate():
    import subprocess
    import sys
    from pathlib import Path

    root = Path(__file__).resolve().parents[2]
    r = subprocess.run(
        [sys.executable, "eval/matching/run_eval.py"], cwd=root, capture_output=True, text=True
    )
    assert r.returncode == 0, r.stderr


def test_pii_guard_ignores_large_integers_but_flags_phones():
    from tools.pii_guard import PHONE

    assert PHONE.search("maximum: 1000000000") is None
    assert PHONE.search("call 415 867 " + "5309") is not None  # pii-guard: allow
