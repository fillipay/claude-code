"""Idempotency-Key on creating POSTs (§14): responses cached 24h in Redis."""

from __future__ import annotations

import json
import re
from collections.abc import Awaitable, Callable

import redis
from fastapi import Request, Response
from mb_core.config import get_settings
from mb_core.crypto import keyed_hash

from mb_api.deps.ratelimit import redis_client
from mb_api.errors import PROBLEM

CREATING_POSTS = re.compile(r"^/v1/(scans|claims|me/export)$")
TTL = 24 * 3600


async def idempotency(request: Request, call_next: Callable[[Request], Awaitable[Response]]) -> Response:
    if request.method != "POST" or not CREATING_POSTS.match(request.url.path):
        return await call_next(request)
    key = request.headers.get("idempotency-key")
    if not key or len(key) > 100:
        body = {"type": "about:blank", "title": "Idempotency-Key header required", "status": 400}
        return Response(json.dumps(body), status_code=400, media_type=PROBLEM)
    auth = request.headers.get("authorization", "")
    body_bytes = await request.body()
    rkey = "idem:" + keyed_hash(get_settings().hmac_key, f"{auth}|{request.url.path}|{key}")
    fingerprint = keyed_hash(get_settings().hmac_key, body_bytes.decode(errors="replace"))
    r = redis_client()
    try:
        cached = r.get(rkey)
    except redis.RedisError:
        cached = None
    if cached:
        data = json.loads(cached)
        if data["fp"] != fingerprint:
            body = {
                "type": "about:blank",
                "title": "Idempotency-Key reused with a different request",
                "status": 422,
            }
            return Response(json.dumps(body), status_code=422, media_type=PROBLEM)
        return Response(
            data["body"],
            status_code=data["status"],
            media_type=data["ct"],
            headers={"Idempotent-Replayed": "true"},
        )
    response = await call_next(request)
    if 200 <= response.status_code < 300:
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
    return response
