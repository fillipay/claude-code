from __future__ import annotations

import httpx
from mb_core.config import get_settings

from mb_api.errors import Problem


def verify_turnstile(token: str | None) -> None:
    """Cloudflare Turnstile on signup and scan. Skipped when no secret is configured (local)."""
    secret = get_settings().turnstile_secret_key
    if not secret:
        return
    if not token:
        raise Problem(400, "Bot check required")
    r = httpx.post(
        "https://challenges.cloudflare.com/turnstile/v0/siteverify",
        data={"secret": secret, "response": token},
        timeout=10,
    )
    if r.status_code >= 400 or not r.json().get("success"):
        raise Problem(400, "Bot check failed")
