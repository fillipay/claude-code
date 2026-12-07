# ADR-0003: Claim state machine amendments; not_mine tombstones; `any` eligibility

Status: accepted · Date: 2026-12-07

- `started|preparing → submitted_by_user` allowed: users may file without finishing our checklist.
- `expired → submitted_by_user` allowed: a user who filed before the deadline but tells us later is
  not stuck. Still user-only (R1).
- BR9 "delete not_mine matches" is implemented as `matches.status = 'dismissed'` (a tombstone).
  Deleting the row would let the next rematch resurrect it, contradicting Appendix B.
- R12 vs §10.3: for `logic = any`, a result is `eligible` only once every required criterion has
  an answer and at least one is `yes`. Unanswered required criteria → `incomplete`.
- `claims.match_id` uses `ON DELETE NO ACTION` (checked at statement end) instead of RESTRICT so
  the account-deletion cascade cannot fail on ordering.
- The R2 disclosure reads "If this is yours, you can claim it for free directly from the state of
  {STATE}…" so it doesn't imply an unverified match is theirs (R4). Counsel to approve the wording.
