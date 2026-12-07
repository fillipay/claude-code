"""Copy rules (BLUEPRINT §13.3, R2, R4). Shared by copy lint and server templates."""

from __future__ import annotations

import re

BANNED_PHRASES: tuple[str, ...] = (
    "guaranteed",
    "you are owed",
    "free money",
    "government approved",
    "act now or lose it",
)
_BANNED_RE = re.compile("|".join(re.escape(p) for p in BANNED_PHRASES), re.IGNORECASE)


def find_banned(text: str) -> list[str]:
    return sorted({m.group(0).lower() for m in _BANNED_RE.finditer(text)})


def free_claim_disclosure(state: str) -> str:
    """R2 text, amended per review so it does not imply an unverified match is theirs (R4)."""
    return (
        f"If this is yours, you can claim it for free directly from the state of {state}. "
        "MoneyBack helps you find and track it."
    )


EMAIL_FOOTER = (
    "MoneyBack will never ask for your Social Security number by email or text. "
    "You can always claim unclaimed property for free directly from the state."
)
