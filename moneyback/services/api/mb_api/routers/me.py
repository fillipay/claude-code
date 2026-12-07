from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi import APIRouter, Header, Query, Request
from fastapi.responses import Response
from mb_core.config import get_settings
from mb_core.crypto import keyed_hash, sha256_hex
from mb_core.db.models import (
    AuditLog,
    Consent,
    DataExport,
    FeatureFlag,
    NotificationPrefs,
    Profile,
    ProfileAddress,
    ProfileEntity,
    ProfileName,
    User,
)
from mb_core.storage import get_storage
from sqlalchemy import func, select

from mb_api.deps.auth import DB, CurrentUser
from mb_api.deps.ratelimit import hit
from mb_api.errors import Problem, not_found
from mb_api.schemas import (
    AcceptedOut,
    AddressIn,
    AddressOut,
    ConsentIn,
    EntityIn,
    EntityOut,
    NameIn,
    NameOut,
    PrefsIO,
    ProfileIn,
    ProfileOut,
    UserOut,
)
from mb_api.services import profile as ps
from mb_api.services.audit import audit

router = APIRouter(prefix="/v1", tags=["me"])
PUBLIC_FLAGS = ("llm_extraction", "sms")
NAME_CHANGE_ALERT = 20


def _profile(db: DB, user: User) -> Profile:
    p = db.scalars(select(Profile).where(Profile.user_id == user.id)).first()
    if p is None:
        p = Profile(user_id=user.id)
        db.add(p)
        db.flush()
    return p


def _profile_out(p: Profile) -> ProfileOut:
    return ProfileOut(
        birth_year=p.birth_year,
        birth_month=p.birth_month,
        scan_nationwide=p.scan_nationwide,
        completeness_score=p.completeness_score,
        names=[NameOut.model_validate(x, from_attributes=True) for x in p.names],
        addresses=[AddressOut.model_validate(x, from_attributes=True) for x in p.addresses],
        entities=[EntityOut.model_validate(x, from_attributes=True) for x in p.entities],
    )


def _touch(db: DB, p: Profile) -> None:
    db.flush()
    db.refresh(p)
    p.completeness_score = ps.completeness(p)


@router.get("/me", response_model=UserOut)
def get_me(user: CurrentUser, db: DB) -> UserOut:
    p = _profile(db, user)
    flags = {
        f.key: f.enabled for f in db.scalars(select(FeatureFlag).where(FeatureFlag.key.in_(PUBLIC_FLAGS)))
    }
    return UserOut(
        id=user.id,
        email=user.email,
        role=user.role,
        plan=user.plan,
        idv_status=user.idv_status,
        free_full_claim_used=user.free_full_claim_used,
        timezone=user.timezone,
        flags=flags,
        profile_complete=ps.is_complete(p),
        completeness_score=p.completeness_score,
    )


@router.get("/me/profile", response_model=ProfileOut)
def get_profile(user: CurrentUser, db: DB) -> ProfileOut:
    return _profile_out(_profile(db, user))


@router.put("/me/profile", response_model=ProfileOut)
def put_profile(body: ProfileIn, user: CurrentUser, db: DB) -> ProfileOut:
    p = _profile(db, user)
    p.birth_year, p.birth_month, p.scan_nationwide = body.birth_year, body.birth_month, body.scan_nationwide
    _touch(db, p)
    return _profile_out(p)


def _name_change_guard(db: DB, user: User) -> None:
    since = datetime.now(UTC) - timedelta(days=1)
    n = db.scalar(
        select(func.count())
        .select_from(AuditLog)
        .where(
            AuditLog.actor_user_id == user.id,
            AuditLog.action == "profile.name_change",
            AuditLog.created_at >= since,
        )
    )
    if (n or 0) >= NAME_CHANGE_ALERT:
        audit(db, user.id, user.role, "abuse.name_change_rate", "user", str(user.id))
        raise Problem(429, "Too many name changes today", "Contact support if you need to update more names.")
    audit(db, user.id, user.role, "profile.name_change", "user", str(user.id))


@router.post("/me/profile/names", response_model=NameOut, status_code=201)
def add_name(body: NameIn, user: CurrentUser, db: DB) -> NameOut:
    p = _profile(db, user)
    if body.kind == "legal" and any(x.kind == "legal" for x in p.names):
        raise Problem(409, "You already have a legal name", "Edit it instead, or add this as a former name.")
    _name_change_guard(db, user)
    pn = ProfileName(profile_id=p.id)
    ps.apply_name(pn, body)
    db.add(pn)
    _touch(db, p)
    return NameOut.model_validate(pn, from_attributes=True)


def _owned(db: DB, model: Any, obj_id: uuid.UUID, user: User) -> Any:
    obj = db.scalars(
        select(model)
        .join(Profile, Profile.id == model.profile_id)
        .where(model.id == obj_id, Profile.user_id == user.id)
    ).first()
    if obj is None:
        raise not_found()
    return obj


@router.patch("/me/profile/names/{name_id}", response_model=NameOut)
def patch_name(name_id: uuid.UUID, body: NameIn, user: CurrentUser, db: DB) -> NameOut:
    pn: ProfileName = _owned(db, ProfileName, name_id, user)
    if pn.kind == "legal" and body.kind != "legal":
        raise Problem(409, "Your legal name cannot change kind")
    _name_change_guard(db, user)
    ps.apply_name(pn, body)
    _touch(db, _profile(db, user))
    return NameOut.model_validate(pn, from_attributes=True)


@router.delete("/me/profile/names/{name_id}", status_code=204)
def delete_name(name_id: uuid.UUID, user: CurrentUser, db: DB) -> Response:
    pn: ProfileName = _owned(db, ProfileName, name_id, user)
    if pn.kind == "legal":
        raise Problem(409, "Your legal name is required")
    db.delete(pn)
    _touch(db, _profile(db, user))
    return Response(status_code=204)


@router.post("/me/profile/addresses", response_model=AddressOut, status_code=201)
def add_address(body: AddressIn, user: CurrentUser, db: DB) -> AddressOut:
    p = _profile(db, user)
    if len(p.addresses) >= 30:
        raise Problem(409, "Address limit reached")
    a = ProfileAddress(profile_id=p.id)
    ps.apply_address(a, body)
    db.add(a)
    _touch(db, p)
    return AddressOut.model_validate(a, from_attributes=True)


@router.patch("/me/profile/addresses/{address_id}", response_model=AddressOut)
def patch_address(address_id: uuid.UUID, body: AddressIn, user: CurrentUser, db: DB) -> AddressOut:
    a: ProfileAddress = _owned(db, ProfileAddress, address_id, user)
    ps.apply_address(a, body)
    _touch(db, _profile(db, user))
    return AddressOut.model_validate(a, from_attributes=True)


@router.delete("/me/profile/addresses/{address_id}", status_code=204)
def delete_address(address_id: uuid.UUID, user: CurrentUser, db: DB) -> Response:
    db.delete(_owned(db, ProfileAddress, address_id, user))
    _touch(db, _profile(db, user))
    return Response(status_code=204)


@router.post("/me/profile/entities", response_model=EntityOut, status_code=201)
def add_entity(body: EntityIn, user: CurrentUser, db: DB) -> EntityOut:
    p = _profile(db, user)
    e = ProfileEntity(profile_id=p.id)
    ps.apply_entity(e, body)
    db.add(e)
    _touch(db, p)
    return EntityOut.model_validate(e, from_attributes=True)


@router.patch("/me/profile/entities/{entity_id}", response_model=EntityOut)
def patch_entity(entity_id: uuid.UUID, body: EntityIn, user: CurrentUser, db: DB) -> EntityOut:
    e: ProfileEntity = _owned(db, ProfileEntity, entity_id, user)
    ps.apply_entity(e, body)
    return EntityOut.model_validate(e, from_attributes=True)


@router.delete("/me/profile/entities/{entity_id}", status_code=204)
def delete_entity(entity_id: uuid.UUID, user: CurrentUser, db: DB) -> Response:
    db.delete(_owned(db, ProfileEntity, entity_id, user))
    _touch(db, _profile(db, user))
    return Response(status_code=204)


@router.get("/me/notification-prefs", response_model=PrefsIO)
def get_prefs(user: CurrentUser, db: DB) -> PrefsIO:
    p = db.get(NotificationPrefs, user.id) or NotificationPrefs(user_id=user.id)
    return PrefsIO(
        email_new_matches=p.email_new_matches if p.email_new_matches is not None else True,
        email_deadlines=p.email_deadlines if p.email_deadlines is not None else True,
        email_marketing=bool(p.email_marketing),
        sms_enabled=bool(p.sms_enabled),
    )


@router.put("/me/notification-prefs", response_model=PrefsIO)
def put_prefs(body: PrefsIO, user: CurrentUser, db: DB) -> PrefsIO:
    p = db.get(NotificationPrefs, user.id)
    if p is None:
        p = NotificationPrefs(user_id=user.id)
        db.add(p)
    if (
        body.sms_enabled
        and not db.scalars(
            select(Consent).where(
                Consent.user_id == user.id, Consent.kind == "sms", Consent.granted.is_(True)
            )
        ).first()
    ):
        raise Problem(409, "SMS needs explicit opt-in consent first (R10)")
    p.email_new_matches, p.email_deadlines = body.email_new_matches, body.email_deadlines
    p.email_marketing, p.sms_enabled = body.email_marketing, body.sms_enabled
    return body


@router.post("/me/consents", response_model=AcceptedOut, status_code=201)
def record_consent(body: ConsentIn, request: Request, user: CurrentUser, db: DB) -> AcceptedOut:
    ip = request.client.host if request.client else ""
    c = Consent(
        user_id=user.id,
        kind=body.kind,
        version=body.version,
        granted=body.granted,
        ip_hash=keyed_hash(get_settings().hmac_key, ip) if ip else None,
        user_agent=(request.headers.get("user-agent") or "")[:200],
    )
    db.add(c)
    if body.kind == "marketing_email":
        prefs = db.get(NotificationPrefs, user.id)
        if prefs:
            prefs.email_marketing = body.granted
    db.flush()
    return AcceptedOut(status="recorded", id=c.id)


@router.post("/me/export", response_model=AcceptedOut, status_code=202)
def request_export(user: CurrentUser, db: DB) -> AcceptedOut:
    hit(f"export:{user.id}", 3, 86400)
    ex = DataExport(user_id=user.id, status="queued")
    db.add(ex)
    db.flush()
    audit(db, user.id, user.role, "privacy.export_requested", "user", str(user.id))
    db.commit()
    from mb_workers.tasks import build_export

    build_export.delay(str(ex.id))
    return AcceptedOut(status="queued", id=ex.id)


@router.get("/me/export/{export_id}/download")
def download_export(
    export_id: uuid.UUID,
    db: DB,
    token: str = Query(max_length=100),
    authorization: str | None = Header(default=None),
) -> Response:
    """Emailed link: token-authenticated, 24h expiry, single-purpose."""
    ex = db.get(DataExport, export_id)
    if ex is None or ex.status != "ready" or not ex.token_hash or not ex.storage_key:
        raise not_found("Export")
    import hmac as _h

    if not _h.compare_digest(ex.token_hash, sha256_hex(token.encode())):
        raise not_found("Export")
    if ex.expires_at is None or ex.expires_at < datetime.now(UTC):
        ex.status = "expired"
        raise Problem(410, "This export link has expired")
    data = get_storage().get(get_settings().s3_bucket_exports, ex.storage_key)
    return Response(
        data,
        media_type="application/json",
        headers={
            "Content-Disposition": f'attachment; filename="moneyback-export-{export_id}.json"',
            "Cache-Control": "no-store",
        },
    )


@router.post("/me/delete", response_model=AcceptedOut, status_code=202)
def request_delete(user: CurrentUser, db: DB) -> AcceptedOut:
    from mb_core.db.models import DeletionRequest
    from mb_workers.notifications import service as notify

    user.deleted_requested_at = datetime.now(UTC)
    from mb_core.db.models import AccountTombstone

    from mb_api.deps.auth import sub_ref

    tomb = db.get(AccountTombstone, sub_ref(user.clerk_user_id)) or AccountTombstone(
        sub_ref=sub_ref(user.clerk_user_id)
    )
    tomb.deleted_at = user.deleted_requested_at
    tomb.free_full_claim_used = tomb.free_full_claim_used or user.free_full_claim_used
    db.add(tomb)
    db.add(DeletionRequest(user_ref=keyed_hash(get_settings().hmac_key, str(user.id))))
    audit(db, user.id, user.role, "privacy.delete_requested", "user", str(user.id))
    notify.enqueue(db, user.id, "account_deletion_confirm", "account_deletion", {})
    from mb_workers.notifications.service import dispatch_due

    db.flush()
    dispatch_due(db, user_id=user.id)  # send the confirmation before the user row disappears
    db.commit()
    from mb_workers.tasks import purge_user

    purge_user.delay(str(user.id))
    return AcceptedOut(status="scheduled", id=None)
