"""Fails if fixtures/seeds/tests look like they contain real PII (§17.4, CLAUDE.md).

- SSN-like patterns (###-##-####)
- emails outside @example.com (allowlist for non-personal, documented addresses)
- US phone numbers outside 555-0100..555-0199
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SSN = re.compile(r"\b(?!000|666|9\d\d)\d{3}-(?!00)\d{2}-(?!0000)\d{4}\b")
EMAIL = re.compile(r"\b[A-Za-z0-9._%+-]+@([A-Za-z0-9.-]+\.[A-Za-z]{2,})\b")
# NANP: area code and exchange both start 2-9, so integers like 1000000000 are not phones.
PHONE = re.compile(r"(?<!\d)(?:\+?1[\s.-]?)?\(?([2-9]\d{2})\)?[\s.-]?([2-9]\d{2})[\s.-]?(\d{4})(?!\d)")
EMAIL_ALLOW_DOMAINS = {"example.com", "example.org", "example.net", "anthropic.com", "moneyback.example"}
EMAIL_ALLOW_EXACT = {"up.dbrequests@cpa.texas.gov"}  # documented public request address (BLUEPRINT §7.1)
SKIP_DIRS = {".git", "node_modules", ".venv", ".next", ".data", "dist", "playwright-report", "test-results"}
SKIP_SUFFIX = {".lock", ".png", ".jpg", ".ico", ".woff", ".woff2", ".pdf"}
SKIP_FILES = {"pnpm-lock.yaml", "uv.lock", "package-lock.json"}


def files() -> list[Path]:
    try:
        out = subprocess.run(
            ["git", "ls-files", "-co", "--exclude-standard"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=True,
        ).stdout.split()
        paths = [ROOT / p for p in out]
    except (subprocess.CalledProcessError, FileNotFoundError):
        paths = [p for p in ROOT.rglob("*") if p.is_file()]
    return [
        p
        for p in paths
        if p.is_file()
        and not (set(p.relative_to(ROOT).parts) & SKIP_DIRS)
        and p.suffix not in SKIP_SUFFIX
        and p.name not in SKIP_FILES
    ]


def scan_text(text: str) -> list[str]:
    hits = []
    for m in SSN.finditer(text):
        hits.append(f"ssn-like: {m.group(0)}")
    for m in EMAIL.finditer(text):
        if m.group(1).lower() not in EMAIL_ALLOW_DOMAINS and m.group(0).lower() not in EMAIL_ALLOW_EXACT:
            hits.append(f"email: {m.group(0)}")
    for m in PHONE.finditer(text):
        area, ex, line = m.groups()
        if ex == "555" and 100 <= int(line) <= 199:
            continue
        if area in {"000"} or len(set(area + ex + line)) == 1:
            continue
        hits.append(f"phone: {m.group(0).strip()}")
    return hits


def main() -> int:
    bad = 0
    for p in files():
        try:
            text = p.read_text(errors="ignore")
        except OSError:
            continue
        for i, line in enumerate(text.splitlines(), 1):
            if "pii-guard: allow" in line:
                continue
            for h in scan_text(line):
                print(f"{p.relative_to(ROOT)}:{i}: {h}")
                bad += 1
    if bad:
        print(f"pii_guard: {bad} finding(s)", file=sys.stderr)
        return 1
    print("pii_guard: clean")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
