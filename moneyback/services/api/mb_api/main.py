from __future__ import annotations

import logging
import time
import uuid
from collections.abc import Awaitable, Callable

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from mb_core.config import get_settings
from mb_core.crypto import keyed_hash
from mb_core.logging import configure_logging, log
from starlette.concurrency import run_in_threadpool

from mb_api import errors
from mb_api.deps.auth import peek_principal
from mb_api.deps.idempotency import idempotency
from mb_api.deps.ratelimit import hit
from mb_api.routers import admin, claims, dev, matches, me, payments, public, scans, settlements, webhooks

logger = logging.getLogger("mb_api")


IP_CEILING_PER_MIN = 1200  # households/offices share an IP
USER_PER_MIN = 300
ANON_PER_MIN = 60


def create_app() -> FastAPI:
    settings = get_settings()
    configure_logging()
    app = FastAPI(
        title="MoneyBack API", version="1.0.0", docs_url="/docs" if settings.env != "production" else None
    )
    errors.install(app)
    app.middleware("http")(idempotency)

    @app.middleware("http")
    async def observe(request: Request, call_next: Callable[[Request], Awaitable[Response]]) -> Response:
        rid = uuid.uuid4().hex[:16]
        start = time.perf_counter()
        # CORS preflights carry no credentials and do no work: never count them against a bucket.
        if request.url.path.startswith("/v1") and settings.env != "test" and request.method != "OPTIONS":
            ip = request.client.host if request.client else "x"
            try:
                # 1) Per-IP ceiling first, before any token work, so forged tokens cannot mint
                #    fresh buckets or force JWKS refetches. 2) Verified users get their own bucket;
                #    missing or invalid tokens share the strict anonymous per-IP bucket.
                hit(f"ipall:{ip}", IP_CEILING_PER_MIN, 60)
                p = await run_in_threadpool(peek_principal, request)
                if p is not None:
                    hit(f"u:{keyed_hash(settings.hmac_key, p.sub)[:24]}", USER_PER_MIN, 60)
                else:
                    hit(f"ip:{ip}", ANON_PER_MIN, 60)
            except errors.Problem as e:
                return Response(
                    f'{{"title":"{e.title}","status":429}}',
                    status_code=429,
                    media_type=errors.PROBLEM,
                    headers={"Retry-After": "60"},
                )
        response = await call_next(request)
        response.headers["X-Request-Id"] = rid
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.headers["Cache-Control"] = response.headers.get("Cache-Control", "no-store")
        if settings.env in ("staging", "production"):
            response.headers["Strict-Transport-Security"] = "max-age=63072000; includeSubDomains; preload"
        # Never log bodies, query strings or user identifiers (§16.2 P3).
        route = request.scope.get("route")
        log(
            logger,
            "request",
            route=getattr(route, "path", "unmatched"),
            method=request.method,
            status_code=response.status_code,
            duration_ms=round((time.perf_counter() - start) * 1000, 1),
            request_id=rid,
        )
        return response

    # Added last = outermost, so 429s and idempotency errors also carry CORS headers
    # (otherwise the browser hides the Problem body from the web app).
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=False,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        allow_headers=["Authorization", "Content-Type", "Idempotency-Key", "cf-turnstile-response"],
    )

    for r in (public, me, scans, matches, settlements, claims, payments, admin, webhooks):
        app.include_router(r.router)
    if settings.auth_mode == "dev" and settings.env in ("local", "test"):
        app.include_router(dev.router)
    return app


app = create_app()
