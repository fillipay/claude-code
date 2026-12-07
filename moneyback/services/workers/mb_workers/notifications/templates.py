"""Email/SMS templates (§13.4). Versioned in repo; copy-lint scans this file."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from mb_core.copy_rules import EMAIL_FOOTER

TEMPLATE_VERSION = "2026-12-07.1"


@dataclass(frozen=True)
class Rendered:
    subject: str
    text: str
    stream: str  # "tx" or "mkt"


_T: dict[str, tuple[str, str, str]] = {
    "scan_complete": (
        "Your MoneyBack scan is ready",
        "We finished checking the states we can search directly. We found {match_count} possible "
        "match(es). Review them here: {url}",
        "tx",
    ),
    "new_matches": (
        "New possible matches found",
        "States published new records and we found {count} new possible match(es) for you. "
        "Review them: {url}",
        "tx",
    ),
    "monthly_digest": (
        "Your monthly MoneyBack summary",
        "This month: {count} possible match(es) and {settlements} settlement(s) "
        "you may be eligible for. {url}",
        "mkt",
    ),
    "claim_reminder": (
        "A reminder about your claim",
        "Your claim is still marked '{status}'. Pick up where you left off: {url}",
        "tx",
    ),
    "settlement_deadline": (
        "Settlement deadline on {deadline}",
        "The claim deadline for '{title}' is {deadline}. If you may be eligible, you can file on the "
        "official site: {url}",
        "tx",
    ),
    "family_invite": (
        "You've been invited to a MoneyBack family plan",
        "Accept the invitation here (expires in 7 days): {url}",
        "tx",
    ),
    "idv_result": ("Identity verification update", "Your identity verification is {result}. {url}", "tx"),
    "account_deletion_confirm": (
        "Your account deletion request",
        "We received your request. Your account and data will be deleted within 30 days.",
        "tx",
    ),
    "data_export_ready": (
        "Your MoneyBack data export",
        "Your data export is ready. The link expires in 24 hours: {url}",
        "tx",
    ),
}

TEMPLATES = frozenset(_T)


def render(template: str, payload: dict[str, Any]) -> Rendered:
    subject, body, stream = _T[template]
    safe = {k: v for k, v in payload.items() if isinstance(v, (str, int, float))}
    return Rendered(subject.format(**safe), body.format(**safe) + "\n\n" + EMAIL_FOOTER, stream)
