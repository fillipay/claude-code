"""Idempotency-Key on creating POSTs (§14): responses cached 24h in Redis.

Keyed on the *verified* user (not the raw Authorization header, which rotates with Clerk session
refreshes), so a retry after a token refresh still replays. A replay re-checks that the account is
active, and a short Redis lock makes concurrent duplicates get 409 instead of running twice.
"""

from __future__ import annotations

import json
import re
from collections.abc import Awaitable, Callable

import redis
from fastapi import Request, Response
from mb_core.config import get_settings
from mb_core.crypto import keyed_hash
from mb_core.db.models import User
from mb_core.db.session import session_scope
from sqlalchemy import select
from starlette.concurrency import run_in_threadpool

from mb_api.deps.auth import peek_principal
from mb_api.deps.ratelimit import redis_client
from mb_api.errors import PROBLEM

CREATING_POSTS = re.compile(r"^/v1/(scans|claims|me/export)$")
TTL = 24 * 3600
LOCK_TTL = 60


def _problem(status: int, title: str) -> Response:
    return Response(
        json.dumps({"type": "about:blank", "title": title, "status": status}), status, media_type=PROBLEM
    )


def _account_active(sub: str) -> bool:
    with session_scope() as s:
        deleted = s.execute(select(User.deleted_requested_at).where(User.clerk_user_id == sub)).first()
    return deleted is not None and deleted[0] is None


async def idempotency(request: Request, call_next: Callable[[Request], Awaitable[Response]]) -> Response:
    if request.method != "POST" or not CREATING_POSTS.match(request.url.path):
        return await call_next(request)
    key = request.headers.get("idempotency-key")
    if not key or len(key) > 100:
        return _problem(400, "Idempotency-Key header required")
    principal = await run_in_threadpool(peek_principal, request)
    if principal is None:
        return await call_next(request)  # the route answers 401; nothing to cache
    hmac_key = get_settings().hmac_key
    body_bytes = await request.body()
    rkey = "idem:" + keyed_hash(hmac_key, f"{principal.sub}|{request.url.path}|{key}")
    fingerprint = keyed_hash(hmac_key, body_bytes.decode(errors="replace"))
    r = redis_client()
    try:
        cached = r.get(rkey)
    except redis.RedisError:
        cached = None
    if cached:
        data = json.loads(cached)
        if data["fp"] != fingerprint:
            return _problem(422, "Idempotency-Key reused with a different request")
        if not await run_in_threadpool(_account_active, principal.sub):
            return _problem(403, "Account deletion in progress")
        return Response(
            data["body"],
            status_code=data["status"],
            media_type=data["ct"],
            headers={"Idempotent-Replayed": "true"},
        )
    try:
        locked = bool(r.set(rkey + ":lock", "1", nx=True, ex=LOCK_TTL))
    except redis.RedisError:
        locked = True  # fail open: the DB unique constraints still prevent duplicate claims
    if not locked:
        return _problem(409, "A request with this Idempotency-Key is already in progress")
    try:
        response = await call_next(request)
        if not 200 <= response.status_code < 300:
            return response
        chunks = [c async for c in response.body_iterator]  # type: ignore[attr-defined]
        payload = b"".join(c if isinstance(c, bytes) else c.encode() for c in chunks)
        try:
            r.setex(
                rkey,
                TTL,
                json.dumps(
                    {
                        "fp": fingerprint,
                        "status": response.status_code,
                        "ct": response.headers.get("content-type", "application/json"),
                        "body": payload.decode(),
                    }
                ),
            )
        except redis.RedisError:
            pass
        return Response(payload, status_code=response.status_code, headers=dict(response.headers))
    finally:
        try:
            r.delete(rkey + ":lock")
        except redis.RedisError:
            pass
