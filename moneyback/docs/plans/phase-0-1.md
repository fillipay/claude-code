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
- Admin **UI** is minimal (sources/runs/settlements review); the admin API is complete.
- Load test (50M records p95) not run here.
- Real state file layouts: adapters are marked `# VERIFY` until checked against real headers.

## Open questions for the user (CLAUDE.md rule 7)
- Every `# VERIFY` value (see `docs/VERIFY.md`).
- Is a paid unlock of holder/amount detail itself a regulated finder fee in any target state?
- Counsel wording for the free-claim disclosure (ADR-0003).
