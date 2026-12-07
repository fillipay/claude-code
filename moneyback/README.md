# MoneyBack

Find unclaimed property and class-action settlements held in your name, then claim them yourself on
the official site, for free. MoneyBack never files, signs or attests on a user's behalf.

`BLUEPRINT.md` is the source of truth; `CLAUDE.md` holds the working rules. Decisions that refine or
deviate from the blueprint are in `docs/adr/`, open legal facts in `docs/VERIFY.md`, and phase
status in `docs/plans/phase-0-1.md`.

> **Repository note.** This project lives in the `moneyback/` subdirectory of an unrelated
> repository because that was the repository attached to the session it was built in. It is
> self-contained (its own `pyproject.toml`, `apps/web/package.json`, Makefile and CI workflow
> scoped to `moneyback/**`) and can be moved to its own repository with `git subtree split`.

## Layout

```
services/core/mb_core      pure domain logic: normalize, matching, claims FSM, eligibility, access policy
services/api/mb_api        FastAPI app (routers thin, services + serializers hold logic and redaction)
services/workers/mb_workers Celery: ingestion, scans, notifications, settlements, privacy jobs
services/workers/prompts   versioned LLM prompts (output is draft-only, human review required)
db/migrations              Alembic (SQL baseline, property_records partition helpers)
apps/web                   Next.js 15 App Router, TypeScript strict, Tailwind, TanStack Query
packages/schemas           OpenAPI + JSON Schemas (web client is generated from openapi.json)
tools/                     synthetic data, seed, pii_guard, copy_lint
eval/                      matching golden set + settlement extraction eval
scripts/smoke.sh           full-stack end-to-end smoke
```

## Quick start (local)

Needs Python 3.12 + [uv](https://docs.astral.sh/uv/), Node 22 + pnpm 9, Docker (or a local
Postgres 16 and Redis 7).

```bash
cp .env.example .env.local     # placeholders only; local dev uses fake IDV/billing/email providers
make setup                     # uv sync + pnpm install
make up                        # postgres, redis, minio, mailpit
make migrate && make seed      # synthetic records for CA/NY/TX, demo users, 20 synthetic settlements
make dev                       # API :8000, worker, beat, web :3000
```

Sign in at http://localhost:3000/login with any `@example.com` address (development sign-in; Clerk
in staging/production). To see matches, onboard as the synthetic demo person **Maya R Quillfeather,
742 Elm St, Oakland CA 94601, 2014–2017**. Identity verification and checkout are simulated by
local stand-in pages; emails land in `.data/outbox/`.

## Checks

```bash
make lint            # ruff, mypy --strict, copy lint, pii_guard, eslint, tsc
make test            # pytest (core/api/workers/tools) + vitest
make eval-matching   # golden-set precision/recall gate (likely precision >= 0.95)
make smoke           # boots API + Celery worker + prod web build on a throwaway DB, runs Playwright + axe
```

`make smoke` drops and recreates `SMOKE_DATABASE_URL` (default `.../moneyback_smoke`; it refuses
names without "smoke") and flushes Redis DB 14. Journeys covered: landing; J1 onboarding → scan →
matches; J2 verify → unlock → verdict; J3 claim checklist → "I submitted it" → paid; J4 settlement
questionnaire → track; billing upgrade; J6 export → delete → fresh sign-up; auth redirect.

## Ground rules (summary)

- Users submit claims themselves; `submitted_by_user` is only set by an authenticated user action.
- No SSNs, full DOBs, bank numbers, ID images or third-party passwords are collected.
- Only synthetic data in the repo (`@example.com`, 555-01xx); `pii_guard` enforces it.
- Redaction happens in API serializers; every `/:id` endpoint has an ownership test.
- `<FreeClaimDisclosure />` renders on every match and paywall view; `copy_lint` enforces it.
- Only `legal_approved` sources are ingested; everything else is a deep link.
