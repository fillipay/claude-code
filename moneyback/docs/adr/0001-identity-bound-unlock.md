# ADR-0001: Full record detail unlocks only for identity-bound name variants

Status: accepted · Date: 2026-12-07

## Context
BLUEPRINT BR3 requires the ID-verified name to fuzzy-match *a* `profile_names` entry. A verified
user could add another person's surname as a `former` name, match that person's records, and
pass BR3 because their own legal name matches. That defeats R6 (self-search only) and §16.5.

## Decision
`mb_core.access.decide()` unlocks a match only when the name variant that produced it is:
- `legal` (or a nickname expansion of it) AND the verified ID name matches that variant; or
- a `former` name that support has verified (`profile_names.former_verified`, set via
  `POST /v1/admin/support/names/{id}/verify-former`, audited).

Business-name matches never unlock in v1 (no proof-of-authority flow).

## Consequences
Users with maiden names need a support step before those matches unlock. Locked matches return
`lock_reason = name_needs_support_review`. Test: `test_former_name_attack_is_blocked`.
