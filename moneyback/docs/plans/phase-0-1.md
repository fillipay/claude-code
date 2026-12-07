# Phase 0 + Phase 1 plan and status

Built in one pass in a `moneyback/` subdirectory of this repository (see README "Repository note").

## Phase 0 — Foundations
- [x] Monorepo layout per §18.5 (uv for Python, pnpm for web)
- [x] Makefile: setup/up/migrate/seed/dev/test/e2e/lint/eval-matching/eval-settlements/openapi/ingest (+ smoke)
- [x] docker-compose (postgres, redis, minio, mailpit)
- [x] FastAPI skeleton: `/v1/healthz`, OpenAPI, Problem Details, allowlisted JSON logging, security headers
- [x] Next.js app with Tailwind, generated API client, dev auth
- [x] Alembic baseline with all §8 tables (+ amendments, ADR-0001..0004), partitions for CA_SCO/NY_OSC/TX_CPA
- [x] CI workflow (`.github/workflows/moneyback-ci.yml` at repo root)
- [x] Synthetic data generator, `pii_guard`, `copy_lint`

## Phase 1 — MVP core
1. [x] `mb_core.normalize` + hypothesis property tests
2. [x] Ingestion pipeline with CA_SCO / NY_OSC / TX_CPA adapters; validation, staging, swap, approve, rollback
3. [x] Profile API + onboarding wizard
4. [x] Matching engine + scan jobs + golden-set eval gate
5. [x] Matches UI with evidence, verdicts, redaction, free-claim disclosure
6. [x] IDV (Stripe Identity / fake) + BR2/BR3 unlock (ADR-0001)
7. [x] Billing (Stripe Checkout / fake), portal, webhooks with idempotency
8. [x] Claims state machine + claim guide UI using `state_rules`
9. [x] Settlements: admin entry, questionnaire, eligibility, feed, 20 synthetic settlements
10. [x] Notifications: scan_complete, new_matches, claim reminders, deadlines (Postmark / outbox)
11. [x] Admin API: sources, runs, settlements, state rules, support lookup (audited, masked)
12. [x] "Other places to check" deep links
13. [x] Privacy: export + delete
14. [x] Copy lint, E2E smoke for J1–J4 + J6

## Not done / deferred (explicitly)
- Phase 2+ features: family plan (J5), SMS via Twilio, partner API, mobile. LLM extraction is built
  behind the `llm_extraction` flag (default off) because §10 needs it, but Phase 2 owns rollout.
- Terraform/AWS infra (`infra/terraform` is empty) — not scheduled in any blueprint phase.
- Admin **UI** is minimal and read-only (sources, ingestion runs); the admin API is complete
  (settlement review, approvals, flags, support lookup are API-only for now).
- Load test (50M records p95) not run here.
- Real state file layouts: adapters are marked `# VERIFY` until checked against real headers.

## Open questions for the user (CLAUDE.md rule 7)
- Every `# VERIFY` value (see `docs/VERIFY.md`).
- Is a paid unlock of holder/amount detail itself a regulated finder fee in any target state?
- Counsel wording for the free-claim disclosure (ADR-0003).

## E2E smoke (`make smoke`) — status: passing (10/10 journeys)
Boots API + real Celery worker + production web build on a throwaway DB with synthetic data and
runs Playwright with axe (WCAG 2 A/AA, serious+critical fail the run). Bugs it found and fixed:
- **DB commit ran after the response was sent** (FastAPI request-scoped yield dependency): clients
  could read stale data right after a 200, and a failed commit still returned 200. Now
  `Depends(get_db, scope="function")`; regression test `test_db_commit.py`.
- **CORS preflights were rate-limited, and 429s had no CORS headers** (CORS was the innermost
  middleware). Preflights are now exempt and CORS is outermost; `test_cors_ratelimit.py`.
- Login form lost input typed before hydration; checklist ticks waited on the server (now optimistic).
- `pii_guard` flagged the integer 1000000000 as a phone number; phone regex now follows NANP rules.

## Review pass (backend + web) — all findings fixed with regression tests
Security/correctness: former-name verification survived edits and matched on surname only;
claim details and data exports bypassed match redaction; a pre-deletion session could re-create
a deleted account (now `account_tombstones`, migration 0002); idempotency keyed on the raw token,
replayed after deletion and had no in-flight lock; forged tokens bypassed the anonymous rate
limit; any user could inflate the public "recovered" metric; naive admin deadlines were stored
as UTC; stale Stripe events could restore Plus (migration 0003); an export racing a purge could
leave a file behind. Web: blank address years blocked onboarding; open redirect via `next=`;
cached data survived sign-out; 422 details were dropped; float rounding on paid amounts;
double submits; lost notification toggles; no 401 handling. Harness: stale-port false passes,
orphaned processes, stale-build API URL, `assert`-based drop guard.

Open questions added:
- The tombstone keeps an HMAC of the auth subject and the free-claim flag after deletion
  (fraud prevention). Confirm with counsel and disclose in the privacy policy.
- Starting a claim keeps that record unlocked after a plan lapses (so users aren't cut off
  mid-claim). A one-month Plus user could start claims on every match; acceptable?
- In production a new Clerk account gets a new subject, so delete + re-signup with the same
  email still resets the free claim. Hashing the email into the tombstone would close it.
