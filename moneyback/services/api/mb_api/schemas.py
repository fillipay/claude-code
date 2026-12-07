"""Request/response models. Strict types + length limits (§16.3)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Any, Generic, Literal, TypeVar

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator, model_validator

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
OptName = Annotated[str | None, StringConstraints(strip_whitespace=True, max_length=80)]
StateCode = Annotated[str, StringConstraints(strip_whitespace=True, to_upper=True, pattern=r"^[A-Z]{2}$")]
Year = Annotated[int, Field(ge=1900, le=2100)]

T = TypeVar("T")


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Page(BaseModel, Generic[T]):
    items: list[T]
    next_cursor: str | None = None


class UserOut(BaseModel):
    id: uuid.UUID
    email: str
    role: str
    plan: str
    idv_status: str
    free_full_claim_used: bool
    timezone: str
    flags: dict[str, bool]
    profile_complete: bool
    completeness_score: int


class ProfileIn(Strict):
    birth_year: Year | None = None
    birth_month: Annotated[int, Field(ge=1, le=12)] | None = None
    scan_nationwide: bool = True


class NameIn(Strict):
    kind: Literal["legal", "former", "nickname", "business"]
    first_name: OptName = None
    middle_name: OptName = None
    last_name: Name
    suffix: Annotated[str | None, StringConstraints(max_length=10)] = None


class NameOut(BaseModel):
    id: uuid.UUID
    kind: str
    first_name: str | None
    middle_name: str | None
    last_name: str
    suffix: str | None
    former_verified: bool


class AddressIn(Strict):
    line1: Annotated[str | None, StringConstraints(strip_whitespace=True, max_length=120)] = None
    line2: Annotated[str | None, StringConstraints(strip_whitespace=True, max_length=120)] = None
    city: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
    state: StateCode
    postal_code: Annotated[
        str | None, StringConstraints(strip_whitespace=True, pattern=r"^\d{5}(-\d{4})?$")
    ] = None
    from_year: Year | None = None
    to_year: Year | None = None

    @model_validator(mode="after")
    def _years(self) -> AddressIn:
        if self.from_year and self.to_year and self.from_year > self.to_year:
            raise ValueError("from_year must be before to_year")
        return self


class AddressOut(BaseModel):
    id: uuid.UUID
    line1: str | None
    line2: str | None
    city: str
    state: str
    postal_code: str | None
    from_year: int | None
    to_year: int | None


class EntityIn(Strict):
    kind: Literal["employer", "bank", "brokerage", "insurer", "utility", "other"]
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
    from_year: Year | None = None
    to_year: Year | None = None


class EntityOut(BaseModel):
    id: uuid.UUID
    kind: str
    name: str
    from_year: int | None
    to_year: int | None


class ProfileOut(BaseModel):
    birth_year: int | None
    birth_month: int | None
    scan_nationwide: bool
    completeness_score: int
    names: list[NameOut]
    addresses: list[AddressOut]
    entities: list[EntityOut]


class ScanOut(BaseModel):
    id: uuid.UUID
    status: str
    trigger: str
    matcher_version: str
    created_at: datetime
    finished_at: datetime | None
    summary: dict[str, Any] | None = None


class MatchOut(BaseModel):
    """§14.3 redaction contract. Locked → holder/ID/exact amount/link are null."""

    id: uuid.UUID
    state: str
    tier: str
    score: float
    property_type: str
    value_display: str
    amount_cents: int | None
    holder_name: str | None
    source_property_id: str | None
    record_url: str | None
    owner_name: str | None
    evidence: dict[str, Any]
    locked: bool
    lock_reason: str | None
    can_unlock_with_free_claim: bool
    free_claim_disclosure: bool
    disclosure_text: str
    status: str
    status_note: str | None
    user_verdict: str | None
    claim_id: uuid.UUID | None


class MatchSummary(BaseModel):
    total: int
    likely: int
    possible: int
    at_least_cents: int
    at_least_display: str
    states: list[str]


class VerdictIn(Strict):
    verdict: Literal["mine", "not_mine", "unsure"]


class CriterionOut(BaseModel):
    id: str
    type: str
    question: str
    required: bool
    proof_hint: str | None = None
    prefill: Literal["yes", "no"] | None = None


class SettlementOut(BaseModel):
    slug: str
    title: str
    defendant: str
    administrator: str | None
    official_url: str | None
    claim_url: str | None
    claim_deadline: datetime | None
    deadline_tz: str | None
    payout_estimate_text: str | None
    proof_required: str | None
    third_party_policy: str
    geography: list[str]
    status: str
    rank_reasons: list[str] = []
    my_result: str | None = None


class SettlementDetailOut(SettlementOut):
    logic: str
    criteria: list[CriterionOut]
    criteria_version: int


class SettlementFeedOut(BaseModel):
    items: list[SettlementOut]
    hidden_count: int


class AnswersIn(Strict):
    answers: dict[Annotated[str, StringConstraints(max_length=40)], Literal["yes", "no", "not_sure"]]


class EligibilityOut(BaseModel):
    result: str
    criteria_version: int
    claim_url: str | None
    proof_hints: list[str]


class ClaimCreate(Strict):
    kind: Literal["property", "settlement"]
    match_id: uuid.UUID | None = None
    settlement_slug: str | None = None

    @model_validator(mode="after")
    def _target(self) -> ClaimCreate:
        if self.kind == "property" and not self.match_id:
            raise ValueError("match_id required for property claims")
        if self.kind == "settlement" and not self.settlement_slug:
            raise ValueError("settlement_slug required for settlement claims")
        return self


class TransitionIn(Strict):
    to_status: Literal[
        "preparing", "submitted_by_user", "info_requested", "approved", "paid", "denied", "started"
    ]
    external_claim_ref: Annotated[str | None, StringConstraints(max_length=64)] = None
    amount_paid_cents: Annotated[int, Field(ge=0, le=10_000_000_00)] | None = None
    note: Annotated[str | None, StringConstraints(max_length=500)] = None


class ChecklistIn(Strict):
    item: Annotated[str, StringConstraints(max_length=60)]
    done: bool


class ClaimEventOut(BaseModel):
    from_status: str | None
    to_status: str
    actor: str
    note: str | None
    created_at: datetime


class ClaimOut(BaseModel):
    id: uuid.UUID
    kind: str
    status: str
    state: str | None
    title: str
    official_url: str | None
    checklist: list[dict[str, Any]]
    external_claim_ref: str | None
    amount_expected_cents: int | None
    amount_paid_cents: int | None
    copy_fields: list[dict[str, str]]
    next_actions: list[str]
    events: list[ClaimEventOut]
    disclosure_text: str | None
    match_id: uuid.UUID | None
    settlement_slug: str | None
    created_at: datetime


class StateRuleOut(BaseModel):
    state: str
    name: str | None
    claim_online: bool
    claim_portal_url: str | None
    search_url: str | None
    typical_processing_days: int | None
    documents_required: list[str]
    notes: str | None


class PrefsIO(Strict):
    email_new_matches: bool = True
    email_deadlines: bool = True
    email_marketing: bool = False
    sms_enabled: bool = False


class ConsentIn(Strict):
    kind: Literal["terms", "privacy", "marketing_email", "sms", "family_scan"]
    version: Annotated[str, StringConstraints(max_length=20)]
    granted: bool


class UrlOut(BaseModel):
    url: str
    session_id: str | None = None


class CheckoutIn(Strict):
    plan: Literal["plus_monthly", "plus_annual"]


class OtherPlaceOut(BaseModel):
    code: str
    name: str
    state: str | None
    kind: str
    url: str


class DevLoginIn(Strict):
    email: Annotated[str, StringConstraints(max_length=120, pattern=r"^[^@\s]+@example\.com$")]
    role: Literal["user", "ops", "support", "admin"] = "user"
    mfa: bool = False

    @field_validator("email")
    @classmethod
    def _lower(cls, v: str) -> str:
        return v.lower()


class TokenOut(BaseModel):
    token: str
    user_id: uuid.UUID


class AcceptedOut(BaseModel):
    status: str
    id: uuid.UUID | None = None
