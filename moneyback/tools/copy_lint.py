"""Copy lint (§17.6): banned phrases + FreeClaimDisclosure on match and paywall views."""

from __future__ import annotations

import re
from pathlib import Path

from mb_core.copy_rules import find_banned

ROOT = Path(__file__).resolve().parents[1]
SCAN = [
    ("apps/web/src", ("*.ts", "*.tsx", "*.mdx")),
    ("services/workers/mb_workers/notifications", ("*.py",)),
    ("services/workers/prompts", ("*.md",)),
]
# Views that MUST render the disclosure (R2): any route under matches/ and any component named *Paywall*.
DISCLOSURE_REQUIRED = [
    re.compile(r"apps/web/src/app/\(app\)/matches/.*page\.tsx$"),
    re.compile(r"apps/web/src/components/.*Paywall.*\.tsx$"),
]
ALLOW_MARK = "copy-lint: allow"


def main() -> int:
    problems: list[str] = []
    for base, globs in SCAN:
        root = ROOT / base
        if not root.exists():
            continue
        for g in globs:
            for p in root.rglob(g):
                rel = str(p.relative_to(ROOT))
                if "/tests/" in rel or rel.endswith(".test.tsx") or rel.endswith(".test.ts"):
                    continue
                for i, line in enumerate(p.read_text().splitlines(), 1):
                    if ALLOW_MARK in line:
                        continue
                    for phrase in find_banned(line):
                        problems.append(f"{rel}:{i}: banned phrase '{phrase}'")
                if (
                    any(rx.search(rel) for rx in DISCLOSURE_REQUIRED)
                    and "FreeClaimDisclosure" not in p.read_text()
                ):
                    problems.append(f"{rel}: must render <FreeClaimDisclosure /> (R2)")
    for pr in problems:
        print(pr)
    if problems:
        return 1
    print("copy_lint: clean")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
