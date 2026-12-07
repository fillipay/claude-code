"""SQLAlchemy 2.0 ORM mappings. The DDL source of truth is the Alembic migration."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    ARRAY,
    BigInteger,
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    SmallInteger,
    Text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship
from sqlalchemy.sql import func


class Base(DeclarativeBase):
    pass


def _pk() -> Mapped[uuid.UUID]:
    return mapped_column(UUID(as_uuid=True), primary_key=True, server_default=func.gen_random_uuid())


def _ts() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class Family(Base):
    __tablename__ = "families"
    id: Mapped[uuid.UUID] = _pk()
    owner_user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    max_members: Mapped[int] = mapped_column(Integer, default=6)
    created_at: Mapped[datetime] = _ts()


class User(Base):
    __tablename__ = "users"
    id: Mapped[uuid.UUID] = _pk()
    clerk_user_id: Mapped[str] = mapped_column(Text, unique=True)
    email: Mapped[str] = mapped_column(Text, unique=True)
    phone_e164: Mapped[str | None] = mapped_column(Text)
    role: Mapped[str] = mapped_column(Text, default="user")
    plan: Mapped[str] = mapped_column(Text, default="free")
    family_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("families.id"))
    idv_status: Mapped[str] = mapped_column(Text, default="none")
    idv_verified_name: Mapped[str | None] = mapped_column(Text)
    idv_provider_ref: Mapped[str | None] = mapped_column(Text)
    free_full_claim_used: Mapped[bool] = mapped_column(Boolean, default=False)
    timezone: Mapped[str] = mapped_column(Text, default="America/New_York")
    deleted_requested_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = _ts()
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
    profile: Mapped[Profile | None] = relationship(back_populates="user", uselist=False)


class FamilyInvite(Base):
    __tablename__ = "family_invites"
    id: Mapped[uuid.UUID] = _pk()
    family_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("families.id"))
    email: Mapped[str] = mapped_column(Text)
    token_hash: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = _ts()


class Profile(Base):
    __tablename__ = "profiles"
    id: Mapped[uuid.UUID] = _pk()
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"), unique=True)
    birth_year: Mapped[int | None] = mapped_column(SmallInteger)
    birth_month: Mapped[int | None] = mapped_column(SmallInteger)
    scan_nationwide: Mapped[bool] = mapped_column(Boolean, default=True)
    completeness_score: Mapped[int] = mapped_column(SmallInteger, default=0)
    created_at: Mapped[datetime] = _ts()
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
    user: Mapped[User] = relationship(back_populates="profile")
    names: Mapped[list[ProfileName]] = relationship(
        cascade="all, delete-orphan", order_by="ProfileName.created_at"
    )
    addresses: Mapped[list[ProfileAddress]] = relationship(
        cascade="all, delete-orphan", order_by="ProfileAddress.created_at"
    )
    entities: Mapped[list[ProfileEntity]] = relationship(
        cascade="all, delete-orphan", order_by="ProfileEntity.created_at"
    )


class ProfileName(Base):
    __tablename__ = "profile_names"
    id: Mapped[uuid.UUID] = _pk()
    profile_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("profiles.id"))
    kind: Mapped[str] = mapped_column(Text)
    first_name: Mapped[str | None] = mapped_column(Text)
    middle_name: Mapped[str | None] = mapped_column(Text)
    last_name: Mapped[str] = mapped_column(Text)
    suffix: Mapped[str | None] = mapped_column(Text)
    first_norm: Mapped[str | None] = mapped_column(Text)
    middle_norm: Mapped[str | None] = mapped_column(Text)
    last_norm: Mapped[str | None] = mapped_column(Text)
    first_initial: Mapped[str | None] = mapped_column(Text)
    last_phonetic: Mapped[str | None] = mapped_column(Text)
    business_norm: Mapped[str | None] = mapped_column(Text)
    former_verified: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = _ts()


class ProfileAddress(Base):
    __tablename__ = "profile_addresses"
    id: Mapped[uuid.UUID] = _pk()
    profile_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("profiles.id"))
    line1: Mapped[str | None] = mapped_column(Text)
    line2: Mapped[str | None] = mapped_column(Text)
    city: Mapped[str] = mapped_column(Text)
    state: Mapped[str] = mapped_column(Text)
    postal_code: Mapped[str | None] = mapped_column(Text)
    from_year: Mapped[int | None] = mapped_column(SmallInteger)
    to_year: Mapped[int | None] = mapped_column(SmallInteger)
    street_norm: Mapped[str | None] = mapped_column(Text)
    city_norm: Mapped[str | None] = mapped_column(Text)
    zip5: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = _ts()


class ProfileEntity(Base):
    __tablename__ = "profile_entities"
    id: Mapped[uuid.UUID] = _pk()
    profile_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("profiles.id"))
    kind: Mapped[str] = mapped_column(Text)
    name: Mapped[str] = mapped_column(Text)
    name_norm: Mapped[str] = mapped_column(Text)
    from_year: Mapped[int | None] = mapped_column(SmallInteger)
    to_year: Mapped[int | None] = mapped_column(SmallInteger)
    created_at: Mapped[datetime] = _ts()


class Consent(Base):
    __tablename__ = "consents"
    id: Mapped[uuid.UUID] = _pk()
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"))
    kind: Mapped[str] = mapped_column(Text)
    version: Mapped[str] = mapped_column(Text)
    granted: Mapped[bool] = mapped_column(Boolean)
    ip_hash: Mapped[str | None] = mapped_column(Text)
    user_agent: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = _ts()


class DataSource(Base):
    __tablename__ = "data_sources"
    code: Mapped[str] = mapped_column(Text, primary_key=True)
    state: Mapped[str | None] = mapped_column(Text)
    kind: Mapped[str] = mapped_column(Text)
    method: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text)
    name: Mapped[str | None] = mapped_column(Text)
    legal_basis: Mapped[str | None] = mapped_column(Text)
    legal_approved: Mapped[bool] = mapped_column(Boolean, default=False)
    terms_checked_at: Mapped[date | None] = mapped_column(Date)
    deeplink_template: Mapped[str | None] = mapped_column(Text)
    cadence_cron: Mapped[str | None] = mapped_column(Text)
    config: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class IngestionRun(Base):
    __tablename__ = "ingestion_runs"
    id: Mapped[uuid.UUID] = _pk()
    source_code: Mapped[str] = mapped_column(Text, ForeignKey("data_sources.code"))
    file_sha256: Mapped[str] = mapped_column(Text)
    s3_key: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text)
    rows_total: Mapped[int | None] = mapped_column(BigInteger)
    rows_loaded: Mapped[int | None] = mapped_column(BigInteger)
    rows_rejected: Mapped[int | None] = mapped_column(BigInteger)
    value_total_cents: Mapped[int | None] = mapped_column(BigInteger)
    validation_report: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    started_at: Mapped[datetime] = _ts()
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    approved_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))


class PropertyRecord(Base):
    __tablename__ = "property_records"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    source_code: Mapped[str] = mapped_column(Text, primary_key=True)
    state: Mapped[str] = mapped_column(Text)
    ingestion_run_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    source_property_id: Mapped[str] = mapped_column(Text)
    owner_type: Mapped[str] = mapped_column(Text)
    owner_raw: Mapped[str] = mapped_column(Text)
    first_norm: Mapped[str | None] = mapped_column(Text)
    middle_norm: Mapped[str | None] = mapped_column(Text)
    last_norm: Mapped[str | None] = mapped_column(Text)
    business_norm: Mapped[str | None] = mapped_column(Text)
    first_initial: Mapped[str | None] = mapped_column(Text)
    last_phonetic: Mapped[str | None] = mapped_column(Text)
    co_owner_raw: Mapped[str | None] = mapped_column(Text)
    street_norm: Mapped[str | None] = mapped_column(Text)
    city_norm: Mapped[str | None] = mapped_column(Text)
    addr_state: Mapped[str | None] = mapped_column(Text)
    zip5: Mapped[str | None] = mapped_column(Text)
    holder_name: Mapped[str | None] = mapped_column(Text)
    holder_norm: Mapped[str | None] = mapped_column(Text)
    property_type: Mapped[str] = mapped_column(Text)
    amount_cents: Mapped[int | None] = mapped_column(BigInteger)
    amount_band: Mapped[str | None] = mapped_column(Text)
    reported_year: Mapped[int | None] = mapped_column(SmallInteger)
    record_url: Mapped[str | None] = mapped_column(Text)


class ScanJob(Base):
    __tablename__ = "scan_jobs"
    id: Mapped[uuid.UUID] = _pk()
    profile_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("profiles.id"))
    trigger: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text)
    matcher_version: Mapped[str] = mapped_column(Text)
    stats: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = _ts()


class Match(Base):
    __tablename__ = "matches"
    id: Mapped[uuid.UUID] = _pk()
    profile_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("profiles.id"))
    record_state: Mapped[str] = mapped_column(Text)
    source_code: Mapped[str] = mapped_column(Text)
    record_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    source_property_id: Mapped[str] = mapped_column(Text)
    score: Mapped[Decimal] = mapped_column(Numeric(4, 3))
    tier: Mapped[str] = mapped_column(Text)
    evidence: Mapped[dict[str, Any]] = mapped_column(JSONB)
    matcher_version: Mapped[str] = mapped_column(Text)
    user_verdict: Mapped[str | None] = mapped_column(Text)
    verdict_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(Text, default="active")
    unlocked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    first_seen_at: Mapped[datetime] = _ts()
    last_seen_at: Mapped[datetime] = _ts()


class Settlement(Base):
    __tablename__ = "settlements"
    id: Mapped[uuid.UUID] = _pk()
    slug: Mapped[str] = mapped_column(Text, unique=True)
    title: Mapped[str] = mapped_column(Text)
    defendant: Mapped[str] = mapped_column(Text)
    court: Mapped[str | None] = mapped_column(Text)
    case_number: Mapped[str | None] = mapped_column(Text)
    administrator: Mapped[str | None] = mapped_column(Text)
    official_url: Mapped[str | None] = mapped_column(Text)
    claim_url: Mapped[str | None] = mapped_column(Text)
    claim_deadline: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    deadline_tz: Mapped[str | None] = mapped_column(Text)
    fund_total_cents: Mapped[int | None] = mapped_column(BigInteger)
    payout_estimate_text: Mapped[str | None] = mapped_column(Text)
    proof_required: Mapped[str | None] = mapped_column(Text)
    third_party_policy: Mapped[str] = mapped_column(Text, default="unknown")
    geography: Mapped[list[str]] = mapped_column(ARRAY(Text), default=lambda: ["US"])
    status: Mapped[str] = mapped_column(Text)
    criteria: Mapped[dict[str, Any]] = mapped_column(JSONB)
    criteria_version: Mapped[int] = mapped_column(Integer, default=1)
    extracted_by: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    reviewed_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    source_text: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = _ts()
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class SettlementAnswer(Base):
    __tablename__ = "settlement_answers"
    id: Mapped[uuid.UUID] = _pk()
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"))
    settlement_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("settlements.id"))
    criteria_version: Mapped[int] = mapped_column(Integer)
    answers: Mapped[dict[str, Any]] = mapped_column(JSONB)
    result: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = _ts()


class LlmCall(Base):
    __tablename__ = "llm_calls"
    id: Mapped[uuid.UUID] = _pk()
    purpose: Mapped[str] = mapped_column(Text)
    model: Mapped[str] = mapped_column(Text)
    prompt_version: Mapped[str] = mapped_column(Text)
    input_tokens: Mapped[int | None] = mapped_column(Integer)
    output_tokens: Mapped[int | None] = mapped_column(Integer)
    cost_estimate_microusd: Mapped[int | None] = mapped_column(BigInteger)
    settlement_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    ok: Mapped[bool] = mapped_column(Boolean)
    created_at: Mapped[datetime] = _ts()


class Claim(Base):
    __tablename__ = "claims"
    id: Mapped[uuid.UUID] = _pk()
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"))
    kind: Mapped[str] = mapped_column(Text)
    match_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("matches.id"))
    settlement_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("settlements.id"))
    state: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text)
    status_entered_at: Mapped[datetime] = _ts()
    reminders_sent: Mapped[int] = mapped_column(Integer, default=0)
    checklist: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    external_claim_ref: Mapped[str | None] = mapped_column(Text)
    amount_expected_cents: Mapped[int | None] = mapped_column(BigInteger)
    amount_paid_cents: Mapped[int | None] = mapped_column(BigInteger)
    paid_proof_s3_key: Mapped[str | None] = mapped_column(Text)
    next_reminder_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = _ts()
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
    events: Mapped[list[ClaimEvent]] = relationship(
        order_by="ClaimEvent.created_at", cascade="all, delete-orphan"
    )


class ClaimEvent(Base):
    __tablename__ = "claim_events"
    id: Mapped[uuid.UUID] = _pk()
    claim_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("claims.id"))
    from_status: Mapped[str | None] = mapped_column(Text)
    to_status: Mapped[str] = mapped_column(Text)
    actor: Mapped[str] = mapped_column(Text)
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    note: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = _ts()


class StateRule(Base):
    __tablename__ = "state_rules"
    state: Mapped[str] = mapped_column(Text, primary_key=True)
    name: Mapped[str | None] = mapped_column(Text)
    claim_online: Mapped[bool] = mapped_column(Boolean, default=False)
    claim_portal_url: Mapped[str | None] = mapped_column(Text)
    search_url: Mapped[str | None] = mapped_column(Text)
    typical_processing_days: Mapped[int | None] = mapped_column(Integer)
    documents_required: Mapped[list[str]] = mapped_column(JSONB, default=list)
    success_fee_allowed: Mapped[bool] = mapped_column(Boolean, default=False)
    fee_cap_pct: Mapped[Decimal | None] = mapped_column(Numeric(5, 2))
    finder_registration_required: Mapped[bool | None] = mapped_column(Boolean)
    finder_wait_period_days: Mapped[int | None] = mapped_column(Integer)
    legal_review_ref: Mapped[str | None] = mapped_column(Text)
    legal_reviewed_at: Mapped[date | None] = mapped_column(Date)
    notes: Mapped[str | None] = mapped_column(Text)


class Subscription(Base):
    __tablename__ = "subscriptions"
    id: Mapped[uuid.UUID] = _pk()
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"))
    stripe_customer_id: Mapped[str] = mapped_column(Text)
    stripe_subscription_id: Mapped[str | None] = mapped_column(Text, unique=True)
    plan: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text)
    current_period_end: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_event_created: Mapped[int | None] = mapped_column(BigInteger)  # Stripe event.created
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class StripeEvent(Base):
    __tablename__ = "stripe_events"
    event_id: Mapped[str] = mapped_column(Text, primary_key=True)
    type: Mapped[str] = mapped_column(Text)
    processed_at: Mapped[datetime] = _ts()


class Notification(Base):
    __tablename__ = "notifications"
    id: Mapped[uuid.UUID] = _pk()
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"))
    channel: Mapped[str] = mapped_column(Text)
    template: Mapped[str] = mapped_column(Text)
    dedupe_key: Mapped[str] = mapped_column(Text)
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB)
    status: Mapped[str] = mapped_column(Text)
    send_after: Mapped[datetime] = _ts()
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    provider_ref: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = _ts()


class NotificationPrefs(Base):
    __tablename__ = "notification_prefs"
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"), primary_key=True)
    email_new_matches: Mapped[bool] = mapped_column(Boolean, default=True)
    email_deadlines: Mapped[bool] = mapped_column(Boolean, default=True)
    email_marketing: Mapped[bool] = mapped_column(Boolean, default=False)
    sms_enabled: Mapped[bool] = mapped_column(Boolean, default=False)


class AuditLog(Base):
    __tablename__ = "audit_log"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    actor_role: Mapped[str | None] = mapped_column(Text)
    action: Mapped[str] = mapped_column(Text)
    target_type: Mapped[str | None] = mapped_column(Text)
    target_id: Mapped[str | None] = mapped_column(Text)
    metadata_: Mapped[dict[str, Any] | None] = mapped_column("metadata", JSONB)
    ip_hash: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = _ts()


class FeatureFlag(Base):
    __tablename__ = "feature_flags"
    key: Mapped[str] = mapped_column(Text, primary_key=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    description: Mapped[str | None] = mapped_column(Text)
    updated_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class MetricPublic(Base):
    __tablename__ = "metrics_public"
    key: Mapped[str] = mapped_column(Text, primary_key=True)
    value: Mapped[int] = mapped_column(BigInteger)
    as_of: Mapped[date] = mapped_column(Date)


class DeletionRequest(Base):
    __tablename__ = "deletion_requests"
    id: Mapped[uuid.UUID] = _pk()
    user_ref: Mapped[str] = mapped_column(Text)
    requested_at: Mapped[datetime] = _ts()
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    external_cleanup: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)


class AccountTombstone(Base):
    """Survives the purge: HMAC of the auth subject only (migration 0002)."""

    __tablename__ = "account_tombstones"
    sub_ref: Mapped[str] = mapped_column(Text, primary_key=True)
    deleted_at: Mapped[datetime] = _ts()
    free_full_claim_used: Mapped[bool] = mapped_column(Boolean, default=False)


class DataExport(Base):
    __tablename__ = "data_exports"
    id: Mapped[uuid.UUID] = _pk()
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"))
    status: Mapped[str] = mapped_column(Text)
    storage_key: Mapped[str | None] = mapped_column(Text)
    token_hash: Mapped[str | None] = mapped_column(Text)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = _ts()
