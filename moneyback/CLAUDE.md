# CLAUDE.md — Instructions for Claude Code

You are building **MoneyBack**, a platform that finds unclaimed property and class-action settlements for users and guides them through claiming. **`BLUEPRINT.md` is the source of truth.** Read it fully before writing code. If this file and the blueprint conflict, the blueprint wins; flag the conflict to the user.

## How to work

1. **Build in phases, in order** (BLUEPRINT §21). Do not start a phase until the previous phase's Definition of Done passes.
2. At the start of each phase, write a short plan to `docs/plans/phase-N.md` (tasks, files touched, tests to add) and show it to the user before large changes.
3. Work in small, reviewable commits. One logical change per commit. Conventional Commits (`feat:`, `fix:`, `chore:`, `test:`, `docs:`).
4. **Tests come with the code.** Every new module has tests in the same PR. Never mark a task done with failing tests, skipped tests, or lowered coverage gates.
5. After each task run: `make lint && make test`. After matching changes, also `make eval-matching`.
6. Record significant decisions as ADRs in `docs/adr/NNNN-title.md`.
7. When a requirement is ambiguous, choose the more conservative option for users' privacy and legal safety, note it in the plan, and ask the user.

## Non-negotiable rules (from BLUEPRINT §4, §16)

- **Never write code that submits a claim, signs, or attests on a user's behalf.** Users submit on official sites. `submitted_by_user` is set only by an authenticated user action.
- **Never collect or store full SSNs, full dates of birth, bank account numbers, ID images, or third-party passwords.**
- **No real PII anywhere in the repo, fixtures, seeds, tests, or logs.** Use `tools/synth/`. Emails must use `@example.com`; phones must use the 555-01xx range. `tools/pii_guard.py` must pass.
- **No PII in logs or Sentry.** Use the logging allowlist; never log request bodies.
- **Redaction happens in API serializers**, never only in the frontend (§14.3). Keep the contract tests.
- **Render `<FreeClaimDisclosure />`** on every match and paywall view (R2). Copy lint must pass (§13.3).
- **No scraping** of any site. Ingest only sources in `data_sources` with `legal_approved = true`; everything else is a deep link.
- **LLM output never reaches users without human review** (ADR-6). Prompts live in `services/workers/prompts/` and are versioned.
- **Every `/:id` endpoint needs an ownership (IDOR) test.**
- **Compliance flags** (`success_fee`, etc.) default to off and live in the server-side `feature_flags` table.
- Do not invent legal facts (fee caps, registration rules). Use placeholders marked `# VERIFY` and list them for the user.

## Stack (see BLUEPRINT §6)

- Backend: Python 3.12, FastAPI, Pydantic v2, SQLAlchemy 2.0, Alembic, Celery + Redis, Polars, RapidFuzz, jellyfish, usaddress. Tooling: uv, ruff, mypy --strict, pytest, hypothesis, Testcontainers.
- Frontend: Next.js 15 App Router, TypeScript strict, Tailwind, shadcn/ui, TanStack Query, React Hook Form + Zod, openapi-typescript client. Tests: Vitest, Playwright, axe.
- Data: PostgreSQL 16 (pg_trgm, unaccent, fuzzystrmatch, pgcrypto), S3 (MinIO locally).
- Services: Clerk (auth), Stripe Billing + Identity, Postmark, Twilio (Phase 2), Anthropic API (Phase 2), Turnstile, Sentry, OpenTelemetry, PostHog.
- Infra: Terraform → AWS (ECS Fargate, RDS, ElastiCache, S3, KMS, Secrets Manager); Vercel for web; GitHub Actions CI.

## Commands

```
make setup | up | migrate | seed | dev | test | e2e | lint | eval-matching | eval-settlements | openapi
make ingest SOURCE=CA_SCO FILE=path
```
If a command doesn't exist yet, create it in the Makefile as part of Phase 0.

## Code conventions

- Python: domain logic in `services/core/mb_core` (pure, no I/O where possible); API and workers depend on core, never the reverse. Type everything; `mypy --strict` clean. Functions small and named for intent.
- DB: all schema changes via Alembic migrations; migrations must be backward compatible (expand → migrate → contract). Partition helpers for `property_records` live in `db/migrations/helpers.py`.
- API: routers thin; services hold logic; Problem Details errors; cursor pagination; `Idempotency-Key` on creating POSTs.
- Frontend: server components by default; client components only for interactivity. Use the generated API client only. Accessibility: semantic HTML, labels, focus states.
- Money is always integer cents. Times are `TIMESTAMPTZ` in UTC; display in the user's timezone.
- Matching: any scoring change bumps `MATCHER_VERSION` and must keep `likely` precision ≥ 0.95 on the golden set.

## Secrets and external services

- Never commit secrets. Use `.env.local` (gitignored) for local dev and `.env.example` with placeholder values.
- In tests, mock Stripe, Clerk, Postmark, Twilio, and Anthropic at the HTTP boundary (respx / MSW). No network calls in unit or integration tests.

## Definition of Done (every task)

- [ ] Code + tests + docs updated
- [ ] `make lint && make test` green
- [ ] No new PII, secrets, or banned copy
- [ ] OpenAPI client regenerated if API changed
- [ ] Phase plan checklist updated
