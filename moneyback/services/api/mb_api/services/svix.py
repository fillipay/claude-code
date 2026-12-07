"""Clerk webhooks are signed with Svix."""

from __future__ import annotations

import base64
import hashlib
import hmac
import time

from mb_api.errors import Problem


def verify_svix(
    payload: bytes,
    msg_id: str | None,
    ts: str | None,
    sig_header: str | None,
    secret: str,
    now: int | None = None,
) -> None:
    if not (msg_id and ts and sig_header and secret):
        raise Problem(400, "Missing webhook signature")
    try:
        t = int(ts)
    except ValueError as e:
        raise Problem(400, "Bad webhook timestamp") from e
    if abs((now or int(time.time())) - t) > 300:
        raise Problem(400, "Stale webhook")
    key = base64.b64decode(secret.removeprefix("whsec_"))
    expected = base64.b64encode(
        hmac.new(key, f"{msg_id}.{ts}.".encode() + payload, hashlib.sha256).digest()
    ).decode()
    for part in sig_header.split():
        _, _, sig = part.partition(",")
        if hmac.compare_digest(sig, expected):
            return
    raise Problem(400, "Invalid webhook signature")


def sign_svix(payload: bytes, msg_id: str, ts: str, secret: str) -> str:
    key = base64.b64decode(secret.removeprefix("whsec_"))
    return (
        "v1,"
        + base64.b64encode(
            hmac.new(key, f"{msg_id}.{ts}.".encode() + payload, hashlib.sha256).digest()
        ).decode()
    )
