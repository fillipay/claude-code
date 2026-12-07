"""Auth: Clerk session JWT (JWKS) in production; HS256 dev tokens locally (AUTH_MODE=dev)."""

from __future__ import annotations

import time
from dataclasses import dataclass
from functools import lru_cache
from typing import Annotated, Any

import jwt
from fastapi import Depends, Header, Request
from mb_core.config import Settings, get_settings
from mb_core.crypto import keyed_hash
from mb_core.db.models import AccountTombstone, NotificationPrefs, Profile, User
from sqlalchemy import select
from sqlalchemy.orm import Session

from mb_api.deps.db import get_db
from mb_api.errors import Problem


@dataclass(frozen=True)
class Principal:
    sub: str
    email: str | None
    mfa: bool
    claims: dict[str, Any]


@lru_cache(maxsize=2)
def _jwks_client(url: str) -> jwt.PyJWKClient:
    return jwt.PyJWKClient(url, cache_keys=True)


def mint_dev_token(settings: Settings, sub: str, email: str, mfa: bool = False, ttl: int = 3600) -> str:
    if settings.auth_mode != "dev" or settings.env in ("staging", "production"):
        raise Problem(404, "Not found")
    now = int(time.time())
    return jwt.encode(
        {"sub": sub, "email": email, "mfa": mfa, "iat": now, "exp": now + ttl, "iss": "moneyback-dev"},
        settings.dev_jwt_secret,
        algorithm="HS256",
    )


def verify_token(settings: Settings, token: str) -> Principal:
    try:
        if settings.auth_mode == "dev":
            if settings.env in ("staging", "production"):
                raise Problem(500, "Dev auth is not allowed in this environment")
            claims = jwt.decode(token, settings.dev_jwt_secret, algorithms=["HS256"], issuer="moneyback-dev")
            mfa = bool(claims.get("mfa"))
        else:
            key = _jwks_client(settings.clerk_jwks_url).get_signing_key_from_jwt(token)
            claims = jwt.decode(
                token,
                key.key,
                algorithms=["RS256"],
                issuer=settings.clerk_jwt_issuer,
                options={"require": ["exp", "sub"]},
            )
            fva = claims.get("fva")
            mfa = isinstance(fva, list) and len(fva) == 2 and fva[1] != -1
    except jwt.PyJWTError as e:
        raise Problem(401, "Invalid or expired session", type(e).__name__) from e
    return Principal(sub=str(claims["sub"]), email=claims.get("email"), mfa=mfa, claims=claims)


def principal(authorization: Annotated[str | None, Header()] = None) -> Principal:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise Problem(401, "Authentication required")
    return verify_token(get_settings(), authorization.split(" ", 1)[1].strip())


def sub_ref(sub: str) -> str:
    return keyed_hash(get_settings().hmac_key, f"sub:{sub}")


def peek_principal(request: Request) -> Principal | None:
    """Verified principal for middleware (rate limits, idempotency); None if absent or invalid."""
    auth = request.headers.get("authorization") or ""
    if not auth.lower().startswith("bearer "):
        return None
    try:
        return verify_token(get_settings(), auth.split(" ", 1)[1].strip())
    except Problem:
        return None


def provision_user(db: Session, p: Principal) -> User:
    user = db.scalars(select(User).where(User.clerk_user_id == p.sub)).first()
    if user is None:
        if not p.email:
            raise Problem(403, "Account not provisioned")
        tomb = db.get(AccountTombstone, sub_ref(p.sub))
        if tomb is not None:
            iat = p.claims.get("iat")
            # A session issued before the deletion must not silently re-create the account
            # (iat has whole-second precision, so compare whole seconds).
            if not isinstance(iat, int | float) or int(iat) < int(tomb.deleted_at.timestamp()):
                raise Problem(401, "This session ended when the account was deleted")
        user = User(clerk_user_id=p.sub, email=p.email)
        if tomb is not None:
            user.free_full_claim_used = tomb.free_full_claim_used  # deleting does not reset BR3
        db.add(user)
        db.flush()
        db.add(Profile(user_id=user.id))
        db.add(NotificationPrefs(user_id=user.id))
        db.flush()
    return user


def current_user(
    request: Request,
    p: Annotated[Principal, Depends(principal)],
    db: Annotated[Session, Depends(get_db, scope="function")],
) -> User:
    user = provision_user(db, p)
    if user.deleted_requested_at is not None:
        raise Problem(403, "Account deletion in progress")
    request.state.user_id = str(user.id)
    request.state.mfa = p.mfa
    return user


CurrentUser = Annotated[User, Depends(current_user)]
DB = Annotated[Session, Depends(get_db, scope="function")]


def require_role(*roles: str) -> Any:
    def dep(request: Request, user: CurrentUser) -> User:
        if user.role not in roles:
            raise Problem(403, "Insufficient role")
        if not getattr(request.state, "mfa", False):
            raise Problem(403, "Multi-factor authentication required for staff access")
        return user

    return Depends(dep)
