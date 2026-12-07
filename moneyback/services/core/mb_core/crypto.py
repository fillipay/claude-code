"""Keyed hashing. Plain sha256 of an IP or ID is reversible by enumeration (review fix)."""

from __future__ import annotations

import hashlib
import hmac
import secrets


def keyed_hash(key: str, value: str) -> str:
    return hmac.new(key.encode(), value.encode(), hashlib.sha256).hexdigest()


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def new_token() -> str:
    return secrets.token_urlsafe(32)
