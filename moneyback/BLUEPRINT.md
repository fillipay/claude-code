# MoneyBack — Production Blueprint

> **Version:** 1.0 · **Date:** 2026-12-07 · **Status:** Ready for build
> **Working name:** "MoneyBack" (placeholder — run a trademark search before launch)
> **Audience:** Founders, engineers, and Claude Code. This document is the single source of truth for what to build. `CLAUDE.md` tells Claude Code *how* to build it.

---

## Table of contents

1. Product summary
2. Goals, non-goals, success metrics
3. Users and core journeys
4. Legal and compliance rules (hard constraints)
5. System architecture
6. Tech stack (with rationale)
7. Data sources and ingestion pipeline
8. Data model (database schema)
9. Matching engine (unclaimed property)
10. Settlement engine (class actions)
11. Claim workflow (state machine)
12. Business rules (pricing, disclosure, display)
13. Product behaviors and UX (screens, copy, notifications)
14. API specification
15. Admin console (internal ops)
16. Security, privacy, and abuse prevention
17. Harness: testing, evaluation, synthetic data, dev tooling
18. Infrastructure, environments, deployment
19. Observability, SLOs, alerting
20. Analytics and KPIs
21. Build phases with Definition of Done
22. Pre-launch gates (legal, security, ops)
23. Appendices (config examples, pseudocode, env vars, glossary)

---

## 1. Product summary

**One line:** MoneyBack finds money people are owed — unclaimed property held by US states and open class-action settlements they qualify for — and guides them through claiming it in minutes.

**The problem (validated in research):**
- US states hold an estimated $70B+ in unclaimed property belonging to ~1 in 7 Americans (NAUPA). States returned ~$4.49B in FY2024 — a fraction of what is held.
- The FTC's study of 149 consumer class actions found a median claims rate of ~9%. Most eligible people never claim.
- Searching is free but fragmented: 50+ state databases, hundreds of settlement websites, different forms and deadlines, no monitoring.

**The product:**
1. **Scan** — user builds a profile (names, past addresses, employers, banks). The engine matches it against every ingested state record and every open settlement.
2. **Verify** — user confirms which matches are theirs; identity verification unlocks full record detail.
3. **Claim** — guided, pre-filled, step-by-step claiming. **The user submits each claim themselves** on the official state or administrator site (see §4).
4. **Monitor** — continuous re-scanning as states load new records and new settlements open. Deadline and status reminders.

**Business model:** freemium subscription (B2C), family plan, and later a white-label embed for banks/fintechs (B2B2C). Success fees are **off by default** and only enabled per state after legal sign-off (§12).

---

## 2. Goals, non-goals, success metrics

### 2.1 Goals (v1, first 6 months)
- G1. Cover the three largest state datasets with bulk ingestion (CA via public CSV; NY and TX via request-based files) plus deep-link coverage for all other states.
- G2. Match a profile to records with **≥ 95% precision on "Likely yours"** matches (measured on the labeled golden set, §17).
- G3. Track ≥ 20 open, high-value settlements with structured eligibility rules.
- G4. Time from signup to first result **< 3 minutes** (p90).
- G5. Free → paid conversion ≥ 4% of users who receive ≥ 1 verified match.

### 2.2 Non-goals (v1)
- NG1. **No bulk or agent submission of claims** on behalf of users. (Courts and administrators have rejected bulk third-party filing — e.g., the Apple Siri settlement. We are an assistant, not a filer.)
- NG2. No reading of user email inboxes (requires Google restricted-scope verification with an annual paid security assessment — Phase 4 at the earliest).
- NG3. No collection or storage of full SSNs. Ever. If a state form needs SSN, the user types it on the state's own site.
- NG4. No scraping of any site whose terms prohibit it. Search-only states are covered with deep links until a lawful data path exists.
- NG5. No native mobile app in v1 (responsive web first; Expo app in Phase 3).
- NG6. No legal advice. Copy must never tell a user they are legally entitled to a payment.

### 2.3 North-star metric
**Dollars recovered by users per month** (user-reported "paid" claims, with optional proof upload).

---

## 3. Users and core journeys

### 3.1 Personas
| Persona | Description | Key need |
|---|---|---|
| **Maya, 34, renter** | Moved 6 times in 10 years, changed jobs often | Find old deposits, final paychecks, refunds across states |
| **Robert, 67, retiree** | Old brokerage accounts, insurance policies | Find dormant dividends, life insurance; avoid scams |
| **Priya, 45, "sandwich" caregiver** | Manages finances for parents and kids | Family plan, scan on behalf of consenting relatives |
| **Ops analyst (internal)** | Maintains data sources and settlement registry | Reliable ingestion, review queues, audit trail |
| **Partner bank PM (Phase 3)** | Wants an engagement feature for customers | Embeddable widget, API, white-label |

### 3.2 Core journeys

**J1 — First scan (free)**
1. Landing → "See if money is waiting for you" → email or passkey signup.
2. Profile wizard (≤ 3 min): legal name, other names (maiden, nicknames), date of birth (month/year only for matching), current and past addresses (city/state minimum; street optional but improves accuracy), past employers, past banks/brokerages.
3. Scan runs async (target < 10 s p95). Results page shows: count of possible matches, total estimated value range, states involved, number of settlements possibly eligible.
4. Free users see partial detail (state, holder category, value band). Exact holder name, property ID, and exact amount unlock after **identity verification + Plus subscription** (or one free full claim — see §12).

**J2 — Verify and claim unclaimed property**
1. User opens a match → sees evidence ("Name match: exact. Address: same city and ZIP as your 2016 address").
2. User clicks "This is mine" / "Not mine" (feedback feeds matching quality).
3. Identity verification (one-time) via Stripe Identity.
4. Guided claim: per-state checklist (documents required, whether online claim exists, typical processing time), pre-filled values to copy, deep link to the exact record on the state portal where supported.
5. User submits on the state site, returns, clicks "I submitted it," optionally enters the state claim ID.
6. Reminders until user marks "Paid" or "Denied."

**J3 — Settlement eligibility**
1. Settlements feed shows open settlements filtered by the user's profile (state, age, known brands/employers).
2. User answers a short generated questionnaire per settlement (e.g., "Did you own an iPhone between 2014 and 2019?").
3. Engine returns: Eligible / Likely eligible — proof needed / Not eligible.
4. Guided claim: what proof is needed, deadline, link to the official claim form, pre-filled answers to copy. User submits and attests themselves.

**J4 — Monitoring**
- On each state data refresh or new settlement, re-match all affected users; notify only on new or changed matches. Deadline reminders at 14, 3, and 1 days.

**J5 — Family**
- Plus Family (up to 6 people). Adults must accept an email invite and complete their own identity verification before their matches show full detail. Minors are not supported in v1.

**J6 — Account and privacy**
- Export my data (JSON), delete my account (hard delete within 30 days, §16), manage notifications and marketing consent separately.

---

## 4. Legal and compliance rules (HARD CONSTRAINTS)

These rules are enforced in code and must have automated tests. **I am not a lawyer — every rule below requires review by qualified counsel before launch (§22).** They encode a conservative default posture.

### 4.1 Positioning: assistant, not finder or filer
- **R1. User-directed filing only.** The platform never submits a claim, signs, or attests on a user's behalf. All submissions happen on official state/administrator sites by the user. Enforced by: no server-side submission code paths exist; the claim state `submitted_by_user` can only be set by an authenticated user action.
- **R2. Free-claim disclosure.** Every unclaimed-property match screen and every paywall must display: *"You can claim this money for free directly from the state of {STATE}. MoneyBack helps you find and track it."* Stored as a required UI component (`<FreeClaimDisclosure state=... />`); E2E test asserts presence.
- **R3. No success fees on state property by default.** `state_rules.success_fee_allowed` defaults to `false`. Many states license/register finders and cap fees (e.g., Illinois licenses finders and caps fees at 10%; North Carolina requires annual finder registration with a $100 fee and a fee cap). Enabling a fee in any state requires: counsel sign-off recorded in `state_rules.legal_review_ref`, required registration/license on file, and a contract template meeting that state's disclosure requirements.
- **R4. No legal advice.** Copy uses "may be eligible," "possible match." Never "you are owed" for unverified items. Lint rule on UI copy files flags banned phrases (§17.6).

### 4.2 Data handling
- **R5. Public records only for property data.** Ingest only data that a state publishes or provides on request for public use. Record the legal basis for each source in `data_sources.legal_basis` (e.g., "CA SCO public download page", "NY OSC owner-name file request"). Respect every source's stated terms.
- **R6. Self-search and consented family search only.** A user may only scan identities they own or that consented via the family invite flow. No free-text "search anyone" feature. (Prevents use of the platform to locate other people's money for fraud.)
- **R7. Minimum PII.** Collect: names, month/year of birth, addresses, employer/bank names, email, phone (optional). Never collect: full SSN, full DOB day (unless a state form requires it at claim time — the user enters it on the state site), bank account numbers, passwords for third-party sites.
- **R8. ID verification results only.** From Stripe Identity, store verification status, verified name, and verification ID — not images (Stripe holds them).
- **R9. Privacy law compliance.** Support access, deletion, correction, and opt-out rights (CCPA/CPRA and similar state laws). We do not sell or share personal data for cross-context behavioral advertising. Analytics tools receive pseudonymous IDs only.
- **R10. Messaging consent.** Email: transactional vs marketing separated (CAN-SPAM unsubscribe on marketing). SMS: explicit opt-in with TCPA-compliant language, STOP/HELP handling, quiet hours 9pm–8am user local time.

### 4.3 Settlements
- **R11. Respect administrator rules.** Each settlement record stores `third_party_policy` (e.g., `user_must_file`, `tpf_allowed`, `unknown`). We only ever present the official claim link and guidance.
- **R12. Truthful eligibility.** The engine never marks "Eligible" without user-affirmed answers to every required criterion. The user attests on the official form themselves.
- **R13. Deadlines are authoritative from the official source.** If our parsed deadline disagrees with the official site at review, the official site wins; settlements past deadline are auto-closed at 23:59 in the administrator's stated timezone (default America/New_York if unstated).

### 4.4 Marketing
- **R14. No fake urgency, no fabricated testimonials, no implied government affiliation.** Never use state seals or names in a way that implies endorsement. Ads reviewed against FTC guidance.
- **R15. Dollar figures in marketing** must come from the live aggregate metrics table and be labeled ("users have reported recovering $X since {date}").

---

## 5. System architecture

### 5.1 High-level diagram

```mermaid
flowchart LR
  subgraph Client
    W[Next.js Web App]
    A[Admin Console - Next.js /admin]
  end

  subgraph Edge
    CDN[Vercel Edge / CDN]
    TS[Cloudflare Turnstile]
  end

  subgraph API["API (FastAPI, ECS Fargate)"]
    GW[REST API /v1]
    AUTH[Clerk JWT verification]
  end

  subgraph Workers["Workers (Celery, ECS Fargate)"]
    ING[Ingestion workers]
    MAT[Matching workers]
    SET[Settlement extraction workers]
    NOT[Notification workers]
    BEAT[Celery Beat scheduler]
  end

  subgraph Data
    PG[(PostgreSQL 16 - RDS)]
    RD[(Redis - ElastiCache)]
    S3[(S3 - raw files, exports)]
    KMS[AWS KMS]
  end

  subgraph External
    STATES[State unclaimed property files]
    CL[CourtListener API / settlement sites]
    CLAUDE[Anthropic Claude API]
    STRIPE[Stripe Billing + Identity]
    PM[Postmark email]
    TW[Twilio SMS]
    CLERK[Clerk auth]
  end

  W --> CDN --> GW
  A --> CDN
  GW --> AUTH --> CLERK
  GW --> PG
  GW --> RD
  GW --> STRIPE
  BEAT --> RD
  RD --> ING & MAT & SET & NOT
  ING --> STATES
  ING --> S3
  ING --> PG
  MAT --> PG
  SET --> CL
  SET --> CLAUDE
  SET --> PG
  NOT --> PM & TW
  PG -.encrypted.- KMS
  S3 -.encrypted.- KMS
  STRIPE -- webhooks --> GW
```

### 5.2 Components
| Component | Responsibility | Scales by |
|---|---|---|
| **Web app** (Next.js) | Public site, onboarding, dashboard, claim guides | Vercel edge |
| **Admin console** (same Next.js app, `/admin`, separate role) | Source ops, settlement review, support | — |
| **API** (FastAPI) | Auth'd REST, business logic, Stripe webhooks | Horizontal (ECS tasks) |
| **Ingestion workers** | Download/accept files, parse, validate, load, swap | Queue depth; memory-heavy tasks get dedicated queue |
| **Matching workers** | Per-user scans; bulk re-match after loads | Queue depth |
| **Settlement workers** | Fetch notices, LLM extraction to draft, deadline sweeps | Low volume |
| **Notification workers** | Email/SMS fan-out with dedupe and quiet hours | Queue depth |
| **PostgreSQL** | System of record incl. property records (partitioned) | Vertical + read replica |
| **Redis** | Celery broker, rate limits, short caches | — |
| **S3** | Immutable raw source files, data exports | — |

### 5.3 Key architectural decisions (ADRs)
- **ADR-1 Postgres for property records + matching (not Elasticsearch).** Matching uses deterministic blocking keys + B-tree indexes + `pg_trgm`; keeps one datastore, transactional swaps, simpler ops. Revisit if total records > 1B or scan p95 > 10 s.
- **ADR-2 Python backend.** Data ingestion and fuzzy matching ecosystem (Polars, RapidFuzz, usaddress, jellyfish) is strongest in Python. FastAPI gives typed OpenAPI for the TS frontend.
- **ADR-3 Async scans.** Scans are jobs (`scan_jobs`) to keep API latency low and allow re-matching at scale.
- **ADR-4 Partition property records by state** (`LIST` partitioning). Enables atomic per-state reloads via partition swap.
- **ADR-5 Managed auth (Clerk).** Passkeys, MFA, bot protection, session management without building it.
- **ADR-6 LLMs only draft, humans publish.** Claude extracts settlement eligibility into structured JSON; an ops reviewer must approve before users see it.
- **ADR-7 Monorepo** (pnpm workspaces + uv for Python) with shared OpenAPI-generated TS client.

---

## 6. Tech stack

| Layer | Choice | Why |
|---|---|---|
| Language (backend) | **Python 3.12** | Data + matching libraries |
| API framework | **FastAPI** + **Pydantic v2** | Typed, fast, auto OpenAPI |
| ORM / migrations | **SQLAlchemy 2.0** + **Alembic** | Mature, supports partitioning via raw DDL in migrations |
| Background jobs | **Celery 5** + **Redis** broker, **Celery Beat** | Standard, observable, retries |
| Data processing | **Polars** (parsing large CSVs), **RapidFuzz**, **jellyfish** (phonetics), **usaddress** | Speed on 10M+ row files |
| Python tooling | **uv** (deps), **ruff** (lint/format), **mypy --strict**, **pytest**, **hypothesis** | Fast, strict |
| Database | **PostgreSQL 16** (AWS RDS) with `pg_trgm`, `unaccent`, `fuzzystrmatch`, `pgcrypto` | One store, strong indexing |
| Cache / broker | **Redis 7** (ElastiCache) | Celery + rate limits |
| Object storage | **S3** (SSE-KMS, versioning, Object Lock for raw files) | Immutable source of truth |
| Frontend | **Next.js 15** (App Router), **TypeScript strict**, **Tailwind CSS**, **shadcn/ui**, **TanStack Query**, **React Hook Form** + **Zod** | Productive, accessible |
| API client | **openapi-typescript** + **openapi-fetch** generated from FastAPI schema | No hand-written types |
| Auth | **Clerk** (passkeys, email OTP, MFA required for admins) | Managed, secure |
| ID verification | **Stripe Identity** | Simple, no image storage on our side |
| Payments | **Stripe Billing** + Customer Portal | Subscriptions, tax |
| Email | **Postmark** (transactional + separate marketing stream) | Deliverability |
| SMS | **Twilio** (Messaging Service, opt-in) | TCPA tooling |
| LLM | **Anthropic Claude API** (model set via `LLM_MODEL` env var) | Settlement extraction, copy QA |
| Bot protection | **Cloudflare Turnstile** on signup and scan | Abuse control |
| Hosting (web) | **Vercel** | Next.js native |
| Hosting (API/workers) | **AWS ECS Fargate**, **RDS**, **ElastiCache**, **S3**, **KMS**, **Secrets Manager** | Production-grade, compliant |
| IaC | **Terraform** | Reproducible infra |
| CI/CD | **GitHub Actions** | Tests, migrations, deploys |
| Errors | **Sentry** (web + API + workers) | Tracing + errors |
| Metrics/logs/traces | **OpenTelemetry** → **Grafana Cloud** | Vendor-neutral |
| Product analytics | **PostHog** (pseudonymous IDs, no PII properties) | Funnels, flags |
| Feature flags | **PostHog feature flags** + server-side `feature_flags` table for compliance flags | Safe rollout |
| E2E tests | **Playwright** | Critical journeys |
| Frontend unit tests | **Vitest** + **Testing Library** | — |
| Local dev | **Docker Compose**: postgres, redis, minio (S3), mailpit | Full offline stack |

---

## 7. Data sources and ingestion pipeline

### 7.1 Source catalog (v1)

| Source | Method | Cost | Cadence | Notes |
|---|---|---|---|---|
| **California SCO** | Public bulk CSV download (`sco.ca.gov/upd_download_property_records.html`) | Free | Weekly check; CA receives property mainly in June, insurance in December | Largest file. Also "Estates of Deceased Persons" file (Phase 2). |
| **New York OSC** | Owner-name file via request form → secure FTP link; file updated quarterly, re-downloadable | Free | Quarterly | Ops completes request once; worker pulls via SFTP credentials in Secrets Manager. |
| **Texas Comptroller** | Dataset by email request (`up.dbrequests@cpa.texas.gov`) | Free / nominal | On delivery | Ops uploads the file in admin; worker processes. |
| **Other 47 states + DC + PR** | Public-records requests where available; otherwise **deep link** to official search with name prefilled where the URL supports it | Free–low | Per state | Tracked in `data_sources` with status `requested`, `active`, `deeplink_only`. |
| **MissingMoney.com** (NAUPA multi-state search) | Deep link only | Free | — | Never scraped. |
| **Federal** (Treasury savings bonds, IRS unclaimed refunds, HUD/FHA refunds, PBGC, DoL back wages) | Checklist + deep links | Free | Static, reviewed quarterly | Shown as "Other places to check." |
| **Settlements** | CourtListener API (free tier with token) + official settlement websites | Free | Daily discovery, human review | LLM-assisted extraction → review → publish. |
| **User data** | Profile questionnaire | Free | On edit | Phase 3: Plaid transactions (paid per connection). Phase 4: email receipts (Google CASA assessment). |

> **Rule:** A source is only ingested when `data_sources.legal_basis` is filled and `legal_approved = true` (§22). Every source's terms of use are re-checked quarterly by ops (calendar task + admin reminder).

### 7.2 Pipeline stages

```
DISCOVER → ACQUIRE → STORE_RAW → PARSE → NORMALIZE → VALIDATE → STAGE → SWAP → REMATCH → NOTIFY
```

1. **DISCOVER** — Beat schedule per source checks for a new file (HTTP `ETag`/`Last-Modified`, SFTP mtime, or manual upload event).
2. **ACQUIRE** — Download with retries (exponential backoff, max 5), polite rate limits, identifying `User-Agent: MoneyBackBot/1.0 (+https://moneyback.example/bot; ops@...)`.
3. **STORE_RAW** — Write to `s3://mb-raw/{source}/{yyyy}/{mm}/{dd}/{sha256}.{ext}` with Object Lock (compliance mode, 1 year). Record `ingestion_runs` row with hash; skip if hash already processed.
4. **PARSE** — Per-source **adapter** class implementing `SourceAdapter` (below). Streams with Polars lazy frames; never loads full file into memory unbounded.
5. **NORMALIZE** — Map to canonical `PropertyRecordIn` model (names split, addresses parsed, amounts to cents, holder names cleaned, property type mapped to canonical taxonomy).
6. **VALIDATE** — Row-level (required fields, amount ≥ 0) and file-level checks:
   - Row count within ±20% of previous run for the same source (else `needs_review`).
   - ≥ 98% of rows parse successfully (else fail).
   - Total value within ±25% of previous run (else `needs_review`).
   - Schema drift detection: unknown/missing columns → fail with alert.
7. **STAGE** — `COPY` into `property_records_staging_{state}` (unlogged table), build indexes.
8. **SWAP** — In one transaction: detach old partition, attach staged table as the state's partition, keep old as `property_records_{state}_prev` for 7 days (rollback path).
9. **REMATCH** — Enqueue `rematch_state(state, run_id)`: re-run matching for every active profile with any address or employer in that state, or with nationwide scanning on (default on).
10. **NOTIFY** — Diff new matches vs existing; notify users with **new** or **materially changed** (amount change > 10%) matches only.

### 7.3 Adapter interface

```python
class SourceAdapter(Protocol):
    source_code: str  # e.g. "CA_SCO"
    state: str  # e.g. "CA"

    def detect_new(self, last_run: IngestionRun | None) -> AcquireSpec | None: ...
    def acquire(self, spec: AcquireSpec, dest: Path) -> Path: ...
    def parse(self, path: Path) -> Iterator[RawRow]: ...  # streaming
    def normalize(self, row: RawRow) -> PropertyRecordIn | Reject: ...
    def column_contract(self) -> ColumnContract: ...  # for drift detection
```

Each adapter has fixture files (`tests/fixtures/sources/{code}/sample.*`, synthetic data only) and contract tests.

### 7.4 Canonical property taxonomy
`bank_account`, `uncashed_check`, `payroll`, `securities`, `dividends`, `insurance`, `utility_deposit`, `refund_credit`, `safe_deposit_box`, `gift_card`, `court_deposit`, `estate`, `other`. Each adapter maps state codes (e.g., NAUPA standard property codes where present) to this taxonomy via `property_type_map` config.

### 7.5 Amount handling
- Store `amount_cents BIGINT NULL` and `amount_band TEXT NULL` (some states publish bands like "Over $100" instead of exact values).
- Display rule: exact amount if present; band if not; "Amount not listed" otherwise. Never invent amounts.
- Estimated totals in UI use exact amounts + the **lower bound** of bands only.

---

## 8. Data model

All tables have `id UUID PRIMARY KEY DEFAULT gen_random_uuid()`, `created_at TIMESTAMPTZ NOT NULL DEFAULT now()`, `updated_at TIMESTAMPTZ NOT NULL DEFAULT now()` unless noted. Soft deletes are **not** used for personal data — deletion is real (§16.6).

### 8.1 Identity and profile

```sql
CREATE TABLE families (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  owner_user_id UUID NOT NULL,  -- FK added after users table (circular reference)
  max_members INT NOT NULL DEFAULT 6,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE users (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  clerk_user_id TEXT UNIQUE NOT NULL,
  email CITEXT UNIQUE NOT NULL,
  phone_e164 TEXT,
  role TEXT NOT NULL DEFAULT 'user' CHECK (role IN ('user','ops','support','admin')),
  plan TEXT NOT NULL DEFAULT 'free' CHECK (plan IN ('free','plus','family')),
  family_id UUID REFERENCES families(id),
  idv_status TEXT NOT NULL DEFAULT 'none' CHECK (idv_status IN ('none','pending','verified','failed')),
  idv_verified_name TEXT,            -- from Stripe Identity
  idv_provider_ref TEXT,             -- Stripe verification session id
  free_full_claim_used BOOLEAN NOT NULL DEFAULT false,
  timezone TEXT NOT NULL DEFAULT 'America/New_York',
  deleted_requested_at TIMESTAMPTZ,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE family_invites (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  family_id UUID NOT NULL REFERENCES families(id) ON DELETE CASCADE,
  email CITEXT NOT NULL,
  token_hash TEXT NOT NULL,          -- sha256 of invite token
  status TEXT NOT NULL CHECK (status IN ('pending','accepted','revoked','expired')),
  expires_at TIMESTAMPTZ NOT NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- A user has exactly one profile (their own identity).
CREATE TABLE profiles (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id UUID UNIQUE NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  birth_year SMALLINT,
  birth_month SMALLINT CHECK (birth_month BETWEEN 1 AND 12),
  scan_nationwide BOOLEAN NOT NULL DEFAULT true,
  completeness_score SMALLINT NOT NULL DEFAULT 0,  -- 0-100, drives UI nudges
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE profile_names (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  profile_id UUID NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
  kind TEXT NOT NULL CHECK (kind IN ('legal','former','nickname','business')),
  first_name TEXT, middle_name TEXT, last_name TEXT NOT NULL, suffix TEXT,
  -- normalized/blocking fields (computed in app, indexed)
  first_norm TEXT, last_norm TEXT, first_initial CHAR(1),
  last_phonetic TEXT,                -- double metaphone primary
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE profile_addresses (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  profile_id UUID NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
  line1 TEXT, line2 TEXT, city TEXT NOT NULL, state CHAR(2) NOT NULL, postal_code TEXT,
  from_year SMALLINT, to_year SMALLINT,
  street_norm TEXT, city_norm TEXT, zip5 CHAR(5),
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE profile_entities (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  profile_id UUID NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
  kind TEXT NOT NULL CHECK (kind IN ('employer','bank','brokerage','insurer','utility','other')),
  name TEXT NOT NULL,
  name_norm TEXT NOT NULL,
  from_year SMALLINT, to_year SMALLINT,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE consents (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  kind TEXT NOT NULL CHECK (kind IN ('terms','privacy','marketing_email','sms','family_scan')),
  version TEXT NOT NULL,
  granted BOOLEAN NOT NULL,
  ip_hash TEXT, user_agent TEXT,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
```

### 8.2 Sources and property records

```sql
CREATE TABLE data_sources (
  code TEXT PRIMARY KEY,                       -- 'CA_SCO'
  state CHAR(2),
  kind TEXT NOT NULL CHECK (kind IN ('unclaimed_property','settlement','federal')),
  method TEXT NOT NULL CHECK (method IN ('bulk_download','sftp','manual_upload','api','deeplink_only')),
  status TEXT NOT NULL CHECK (status IN ('planned','requested','active','paused','deeplink_only')),
  legal_basis TEXT,
  legal_approved BOOLEAN NOT NULL DEFAULT false,
  terms_checked_at DATE,
  deeplink_template TEXT,                      -- e.g. 'https://.../search?lastName={last}&firstName={first}'
  cadence_cron TEXT,
  config JSONB NOT NULL DEFAULT '{}',
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE ingestion_runs (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  source_code TEXT NOT NULL REFERENCES data_sources(code),
  file_sha256 TEXT NOT NULL,
  s3_key TEXT NOT NULL,
  status TEXT NOT NULL CHECK (status IN ('acquired','parsing','validating','needs_review','staged','swapped','failed','rolled_back')),
  rows_total BIGINT, rows_loaded BIGINT, rows_rejected BIGINT,
  value_total_cents BIGINT,
  validation_report JSONB,
  started_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  finished_at TIMESTAMPTZ,
  approved_by UUID REFERENCES users(id),
  UNIQUE (source_code, file_sha256)
);

CREATE TABLE property_records (
  id UUID NOT NULL DEFAULT gen_random_uuid(),
  state CHAR(2) NOT NULL,
  source_code TEXT NOT NULL,
  ingestion_run_id UUID NOT NULL,
  source_property_id TEXT NOT NULL,            -- state's own ID
  owner_type TEXT NOT NULL CHECK (owner_type IN ('person','business','unknown')),
  owner_raw TEXT NOT NULL,
  first_norm TEXT, middle_norm TEXT, last_norm TEXT, business_norm TEXT,
  first_initial CHAR(1), last_phonetic TEXT,
  co_owner_raw TEXT,
  street_norm TEXT, city_norm TEXT, addr_state CHAR(2), zip5 CHAR(5),
  holder_name TEXT, holder_norm TEXT,
  property_type TEXT NOT NULL,
  amount_cents BIGINT, amount_band TEXT,
  reported_year SMALLINT,
  record_url TEXT,                             -- deep link to official record if available
  PRIMARY KEY (state, id)
) PARTITION BY LIST (state);
-- One partition per state, created by migration helper: property_records_ca, property_records_ny, ...

-- Blocking indexes (created per partition)
CREATE INDEX ON property_records (state, last_norm, first_initial);
CREATE INDEX ON property_records (state, last_phonetic, first_initial);
CREATE INDEX ON property_records (state, business_norm) WHERE owner_type = 'business';
CREATE INDEX ON property_records USING gin (last_norm gin_trgm_ops);   -- fallback fuzzy
```

### 8.3 Matching

```sql
CREATE TABLE scan_jobs (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  profile_id UUID NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
  trigger TEXT NOT NULL CHECK (trigger IN ('user','profile_change','state_reload','scheduled')),
  status TEXT NOT NULL CHECK (status IN ('queued','running','done','failed')),
  matcher_version TEXT NOT NULL,
  stats JSONB,
  started_at TIMESTAMPTZ, finished_at TIMESTAMPTZ,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE matches (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  profile_id UUID NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
  record_state CHAR(2) NOT NULL,
  record_id UUID NOT NULL,
  source_property_id TEXT NOT NULL,            -- stable across reloads
  score NUMERIC(4,3) NOT NULL,                 -- 0.000-1.000
  tier TEXT NOT NULL CHECK (tier IN ('likely','possible')),
  evidence JSONB NOT NULL,                     -- feature values, see §9.5
  matcher_version TEXT NOT NULL,
  user_verdict TEXT CHECK (user_verdict IN ('mine','not_mine','unsure')),
  verdict_at TIMESTAMPTZ,
  status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active','gone','claimed')),
  first_seen_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  last_seen_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  UNIQUE (profile_id, record_state, source_property_id)
);
```

"gone" = record disappeared from the state file (likely claimed by someone or reconciled). Show the user: "This record is no longer listed by the state."

### 8.4 Settlements

```sql
CREATE TABLE settlements (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  slug TEXT UNIQUE NOT NULL,
  title TEXT NOT NULL,
  defendant TEXT NOT NULL,
  court TEXT, case_number TEXT,
  administrator TEXT,
  official_url TEXT NOT NULL,
  claim_url TEXT NOT NULL,
  claim_deadline TIMESTAMPTZ NOT NULL,
  deadline_tz TEXT NOT NULL DEFAULT 'America/New_York',
  fund_total_cents BIGINT,
  payout_estimate_text TEXT,                   -- verbatim-free summary written by ops
  proof_required TEXT NOT NULL CHECK (proof_required IN ('none','optional','required')),
  third_party_policy TEXT NOT NULL DEFAULT 'unknown' CHECK (third_party_policy IN ('user_must_file','tpf_allowed','unknown')),
  geography TEXT[] NOT NULL DEFAULT '{US}',    -- state codes or 'US'
  status TEXT NOT NULL CHECK (status IN ('draft','in_review','published','closed','withdrawn')),
  criteria JSONB NOT NULL,                     -- see §10.2 schema
  criteria_version INT NOT NULL DEFAULT 1,
  extracted_by TEXT CHECK (extracted_by IN ('human','llm')),
  reviewed_by UUID REFERENCES users(id),
  reviewed_at TIMESTAMPTZ,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE settlement_answers (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  settlement_id UUID NOT NULL REFERENCES settlements(id),
  criteria_version INT NOT NULL,
  answers JSONB NOT NULL,
  result TEXT NOT NULL CHECK (result IN ('eligible','likely_proof_needed','not_eligible','incomplete')),
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  UNIQUE (user_id, settlement_id, criteria_version)
);
```

### 8.5 Claims

```sql
CREATE TABLE claims (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  kind TEXT NOT NULL CHECK (kind IN ('property','settlement')),
  match_id UUID REFERENCES matches(id) ON DELETE RESTRICT,   -- SET NULL would break the CHECK below
  settlement_id UUID REFERENCES settlements(id),
  state CHAR(2),
  status TEXT NOT NULL,                        -- see §11 state machine
  external_claim_ref TEXT,                     -- user-entered state/administrator claim number
  amount_expected_cents BIGINT,
  amount_paid_cents BIGINT,                    -- user-reported
  paid_proof_s3_key TEXT,                      -- optional, KMS-encrypted, auto-deleted (§16.6)
  next_reminder_at TIMESTAMPTZ,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  CHECK ((kind='property' AND match_id IS NOT NULL) OR (kind='settlement' AND settlement_id IS NOT NULL))
);

CREATE TABLE claim_events (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  claim_id UUID NOT NULL REFERENCES claims(id) ON DELETE CASCADE,
  from_status TEXT, to_status TEXT NOT NULL,
  actor TEXT NOT NULL CHECK (actor IN ('user','system','support')),
  actor_user_id UUID,
  note TEXT,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
```

### 8.6 Rules, billing, notifications, audit

```sql
CREATE TABLE state_rules (
  state CHAR(2) PRIMARY KEY,
  claim_online BOOLEAN NOT NULL DEFAULT false,
  claim_portal_url TEXT,
  typical_processing_days INT,
  documents_required JSONB NOT NULL DEFAULT '[]',   -- e.g. ["photo_id","proof_of_address_at_time"]
  success_fee_allowed BOOLEAN NOT NULL DEFAULT false,
  fee_cap_pct NUMERIC(5,2),
  finder_registration_required BOOLEAN,
  finder_wait_period_days INT,
  legal_review_ref TEXT,
  legal_reviewed_at DATE,
  notes TEXT
);

CREATE TABLE subscriptions (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  stripe_customer_id TEXT NOT NULL,
  stripe_subscription_id TEXT UNIQUE,
  plan TEXT NOT NULL CHECK (plan IN ('plus_monthly','plus_annual','family_monthly','family_annual')),
  status TEXT NOT NULL,                         -- mirrors Stripe
  current_period_end TIMESTAMPTZ,
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE stripe_events (                    -- idempotency for webhooks
  event_id TEXT PRIMARY KEY,
  type TEXT NOT NULL,
  processed_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE notifications (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  channel TEXT NOT NULL CHECK (channel IN ('email','sms','in_app')),
  template TEXT NOT NULL,
  dedupe_key TEXT NOT NULL,
  payload JSONB NOT NULL,
  status TEXT NOT NULL CHECK (status IN ('queued','sent','failed','suppressed')),
  send_after TIMESTAMPTZ NOT NULL DEFAULT now(),
  sent_at TIMESTAMPTZ,
  UNIQUE (user_id, dedupe_key)
);

CREATE TABLE notification_prefs (
  user_id UUID PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
  email_new_matches BOOLEAN NOT NULL DEFAULT true,
  email_deadlines BOOLEAN NOT NULL DEFAULT true,
  email_marketing BOOLEAN NOT NULL DEFAULT false,
  sms_enabled BOOLEAN NOT NULL DEFAULT false
);

CREATE TABLE audit_log (                        -- append-only; no UPDATE/DELETE grants
  id BIGSERIAL PRIMARY KEY,
  actor_user_id UUID,
  actor_role TEXT,
  action TEXT NOT NULL,                         -- e.g. 'admin.view_user', 'settlement.publish'
  target_type TEXT, target_id TEXT,
  metadata JSONB,
  ip_hash TEXT,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE feature_flags (                    -- compliance-critical flags live server-side
  key TEXT PRIMARY KEY,
  enabled BOOLEAN NOT NULL DEFAULT false,
  description TEXT,
  updated_by UUID,
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE metrics_public (                   -- R15: marketing numbers come only from here
  key TEXT PRIMARY KEY,                         -- 'user_reported_recovered_cents'
  value BIGINT NOT NULL,
  as_of DATE NOT NULL
);
```

---

## 9. Matching engine (unclaimed property)

### 9.1 Principles
- **Deterministic and explainable.** Every match stores the features that produced it. No black-box ML in v1.
- **Precision over recall for "Likely yours."** A false "likely" erodes trust and wastes the user's time; "Possible" absorbs uncertainty.
- **Versioned.** `MATCHER_VERSION` constant (semver). Changing scoring bumps the version and triggers a background re-score.

### 9.2 Normalization (shared library `mb_core.normalize`, used by ingestion AND profiles)
1. Unicode NFKD → strip diacritics → uppercase.
2. Remove punctuation except hyphens and apostrophes inside names; collapse whitespace.
3. Split owner strings into person vs business: business if contains tokens from `business_markers` (INC, LLC, CORP, CO, LTD, TRUST, ESTATE, BANK, CHURCH, etc.).
4. Person name parsing: handle `LAST FIRST MIDDLE`, `LAST, FIRST`, `FIRST MIDDLE LAST` per adapter hint; suffixes (JR, SR, II, III, IV) extracted.
5. Name variants: nickname table (e.g., WILLIAM↔BILL/WILL/BILLY; ROBERT↔BOB/ROB/BOBBY). **Source the table from an openly licensed dataset and record its license in `THIRD_PARTY_DATA.md`.**
6. Phonetic: Double Metaphone primary code of `last_norm`.
7. Addresses: `usaddress` parse → standardized suffixes (STREET→ST, AVENUE→AVE), unit stripped into separate field, ZIP5.
8. Business names: remove legal suffixes and stopwords (THE, OF, AND) → `business_norm`.

### 9.3 Candidate generation (blocking)
For each profile name variant (legal, former, nickname expansions), query each target state partition:
- Block A: `last_norm = :last AND first_initial = :fi`
- Block B: `last_phonetic = :phon AND first_initial = :fi` (catches spelling variants)
- Block C (business names only): `business_norm % :biz` (trigram similarity ≥ 0.6)
- Target states: all states with ingested data if `scan_nationwide`, else states in profile addresses.
- Hard cap 5,000 candidates per block; if exceeded (very common names), require street/ZIP agreement in the SQL filter and log `common_name_capped`.

### 9.4 Scoring features
| Feature | Computation | Range |
|---|---|---|
| `f_last` | Jaro-Winkler(last_norm) | 0–1 |
| `f_first` | max(JW(first), 1.0 if nickname-equivalent, 0.85 if initial-only match) | 0–1 |
| `f_middle` | 1 if middle agrees, 0.5 if either missing, 0 if conflicting initial | 0–1 |
| `f_addr` | 1.0 street+ZIP exact; 0.8 ZIP5 match; 0.6 city+state match; 0.3 state only; 0 none | 0–1 |
| `f_addr_time` | 1 if record `reported_year` within user's address years + 5 yr dormancy window, else 0.5 | 0–1 |
| `f_holder` | 1 if `holder_norm` fuzzy-matches (≥ 0.85) any `profile_entities.name_norm`, else 0 | 0–1 |
| `f_name_freq` | penalty from US Census surname frequency (public data): very common surnames reduce confidence | 0–0.25 penalty |

### 9.5 Score and tiers (v1 weights — tune on golden set)

```
base = 0.30*f_last + 0.25*f_first + 0.05*f_middle + 0.25*f_addr + 0.05*f_addr_time + 0.10*f_holder
score = clamp(base - f_name_freq, 0, 1)

Hard rules (applied before tiering):
- If f_last < 0.85 → reject.
- If f_first < 0.70 → reject.
- If f_middle == 0 (conflicting middle initials) → cap score at 0.60.
- If owner_type == 'business' and profile name kind != 'business' → reject.

Tiers:
- score ≥ 0.85 → 'likely'
- 0.65 ≤ score < 0.85 → 'possible'
- < 0.65 → discard (not stored)
```

`evidence` JSON example:
```json
{
  "name_variant": "legal",
  "f_last": 1.0, "f_first": 1.0, "f_middle": 0.5,
  "f_addr": 0.8, "addr_matched": "zip5", "profile_address_id": "…",
  "f_addr_time": 1.0, "f_holder": 0.0, "f_name_freq": 0.05,
  "explain": ["Exact last and first name", "ZIP code matches your 2014–2017 address"]
}
```
`explain` strings are generated from features by `mb_core.matching.explain()` — never free text from an LLM.

### 9.6 Feedback loop
- `user_verdict` is captured on every match view. Weekly job computes precision by tier and feature bucket from verdicts; dashboard in admin (§15).
- Weight changes are proposed by an analyst, evaluated offline against the golden set + verdict data, and shipped as a new `MATCHER_VERSION` only if precision for `likely` stays ≥ 95% and recall does not drop more than 2 points.

### 9.7 Performance targets
- Single-profile scan across all ingested states: p95 < 10 s, p50 < 3 s.
- Full re-match after a state reload of 1M profiles: < 6 hours, using chunked jobs of 1,000 profiles.

---

## 10. Settlement engine (class actions)

### 10.1 Lifecycle
```
discovered → draft (LLM or human) → in_review → published → closed (deadline passed) | withdrawn
```
- **Discovery:** daily job queries CourtListener for new settlement-approval filings and checks a curated list of administrator "current cases" pages (only where terms allow automated access; otherwise ops adds manually).
- **Extraction (draft):** worker fetches the official settlement website text and the long-form notice, calls Claude with the extraction prompt (§10.4), validates output against the criteria JSON Schema, stores as `draft` with `extracted_by='llm'`.
- **Review (required):** ops reviewer compares draft to the official notice side-by-side in admin, edits, sets `third_party_policy`, and publishes. Publishing writes an `audit_log` entry. **No LLM output reaches users without review.**
- **Closing:** Beat job every 15 minutes closes settlements past `claim_deadline` in `deadline_tz`.

### 10.2 Criteria schema (JSON Schema, stored in `packages/schemas/settlement_criteria.schema.json`)

```json
{
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "type": "object",
  "required": ["criteria", "logic"],
  "properties": {
    "logic": { "enum": ["all", "any"] },
    "criteria": {
      "type": "array",
      "items": {
        "type": "object",
        "required": ["id", "type", "question", "required"],
        "properties": {
          "id": { "type": "string" },
          "type": { "enum": ["owned_product", "used_service", "purchased_in_window", "resident_of", "age_at_least", "received_notice", "employed_by", "account_holder", "free_text_attest"] },
          "question": { "type": "string", "maxLength": 200 },
          "required": { "type": "boolean" },
          "params": {
            "type": "object",
            "properties": {
              "product": { "type": "string" },
              "company": { "type": "string" },
              "date_from": { "type": "string", "format": "date" },
              "date_to": { "type": "string", "format": "date" },
              "states": { "type": "array", "items": { "type": "string", "pattern": "^[A-Z]{2}$" } },
              "min_age": { "type": "integer" }
            }
          },
          "proof_hint": { "type": "string", "maxLength": 200 }
        }
      }
    }
  }
}
```

### 10.3 Eligibility evaluation
- Each criterion answer is `yes | no | not_sure`.
- `logic=all`: any required `no` → `not_eligible`; all required `yes` → `eligible` (or `likely_proof_needed` if `proof_required='required'`); otherwise `incomplete`.
- `logic=any`: any required `yes` → eligible branch; all `no` → `not_eligible`.
- `resident_of` and `age_at_least` can be pre-answered from the profile but **must be shown to the user to confirm** (R12).
- Pre-filtering the feed: settlements are ranked by (a) geography match, (b) profile-entity overlap with `defendant`/`company`, (c) deadline proximity, (d) estimated payout.

### 10.4 Extraction prompt (Claude)

System prompt (stored in `services/workers/prompts/settlement_extract.md`, versioned):
```
You extract structured eligibility data from official class action settlement notices.
Return ONLY JSON matching the provided JSON Schema.
Rules:
- Use only facts stated in the provided text. If a field is not stated, omit it.
- Do not copy sentences from the source; write each question in plain English, under 200 characters, in your own words.
- Dates must be ISO 8601. If the notice gives a deadline without a timezone, set deadline_tz to null.
- Never infer eligibility rules that are not explicitly stated.
- If the text says claims must be filed by the class member personally, set third_party_policy to "user_must_file".
```
Validation: JSON Schema check → date sanity (deadline in future, `date_from ≤ date_to`) → if invalid, retry once with the validation errors, else mark `draft_failed` for manual entry.

LLM config: `LLM_MODEL` env var, `temperature=0`, max 4k output tokens, 60 s timeout, 2 retries with backoff. Log token usage per call to `llm_calls` table (model, tokens, cost estimate, settlement_id) for cost tracking.

---

## 11. Claim workflow (state machine)

### 11.1 States

| Status | Meaning | Set by |
|---|---|---|
| `started` | User opened the claim guide | user |
| `preparing` | User is gathering documents (checklist in progress) | user |
| `ready` | Checklist complete; official link shown | system (checklist done) |
| `submitted_by_user` | User confirms they submitted on the official site | **user only** (R1) |
| `info_requested` | State/administrator asked for more info | user |
| `approved` | User reports approval | user |
| `paid` | User reports payment received (+ optional amount/proof) | user |
| `denied` | User reports denial | user |
| `abandoned` | No activity 90 days after `started`/`preparing` | system |
| `expired` | Settlement deadline passed before `submitted_by_user` | system |

### 11.2 Allowed transitions
```
started → preparing | ready | abandoned | expired
preparing → ready | abandoned | expired
ready → submitted_by_user | abandoned | expired
submitted_by_user → info_requested | approved | denied | paid
info_requested → submitted_by_user | denied | abandoned
approved → paid | denied
abandoned → started            (user resumes)
```
Implemented as an explicit transition table in `mb_core.claims.transitions`; any other transition raises `InvalidTransition` (HTTP 409). Every transition writes `claim_events`.

### 11.3 Reminders (Celery Beat, hourly sweep on `next_reminder_at`)
| Status | Reminder schedule |
|---|---|
| `started`/`preparing` | +2 days, +7 days, +21 days, then auto-`abandoned` at +90 days |
| `ready` | +1 day, +5 days |
| `submitted_by_user` (property) | check-in at `typical_processing_days` for the state, then every 30 days, max 4 |
| `submitted_by_user` (settlement) | at administrator's stated payment date if known, else every 60 days, max 3 |
| settlement claims not yet `submitted_by_user` | deadline −14 d, −3 d, −1 d |

All reminders respect notification prefs, quiet hours (SMS), and the dedupe key `claim:{id}:{status}:{n}`.

---

## 12. Business rules

### 12.1 Plans (initial pricing — test via flags)
| | Free | Plus | Family |
|---|---|---|---|
| Price | $0 | $6.99/mo or $59/yr | $11.99/mo or $99/yr |
| Scans | Unlimited | Unlimited | Unlimited, up to 6 adults |
| Match detail | State, category, value band | Full detail after IDV | Full detail per verified member |
| Guided claims | **1 full claim free** (lifetime) | Unlimited | Unlimited |
| Monitoring alerts | Monthly digest | Real-time | Real-time |
| Settlement eligibility | Top 3 shown | All | All |
| SMS reminders | — | ✓ | ✓ |

### 12.2 Rules
- **BR1.** The free-claim disclosure (R2) appears on every paywall. Paywall copy must not imply the money is inaccessible without paying.
- **BR2.** Full record detail (holder name, exact amount, property ID, deep link) requires **both** IDV verified **and** (Plus/Family **or** unused free full claim). The free full claim is consumed when the user opens full detail on one match.
- **BR3.** IDV verified name must fuzzy-match (JW ≥ 0.90 on last name, first name or nickname-equivalent) a `profile_names` entry; otherwise full detail is blocked and the user is routed to support. Prevents unlocking records for a different identity.
- **BR4.** Refunds: full refund on request within 14 days of first payment if the user never opened full detail on any match; otherwise pro-rated per Stripe policy configured in dashboard.
- **BR5.** Cancellation keeps the account on Free; claims in progress remain visible and trackable.
- **BR6.** Value display: totals use exact amounts plus band lower bounds only (§7.5). Label: "At least $X found".
- **BR7.** Records marked `gone` are excluded from totals.
- **BR8.** Success fee (feature flag `success_fee`, default off) can only activate per state when `state_rules.success_fee_allowed = true` AND a signed contract record exists for the user AND the fee ≤ `fee_cap_pct`.
- **BR9.** Users may delete matches they marked `not_mine`; they are never shown again for that `source_property_id`.

---

## 13. Product behaviors and UX

### 13.1 Design principles
- Calm and trustworthy, not "scammy." No countdown timers, no flashing dollar signs, no stock photos of cash.
- Every number is explainable ("Why am I seeing this?").
- Mobile-first, WCAG 2.2 AA, keyboard accessible, readable at 200% zoom.
- Plain English at roughly grade-8 reading level.

### 13.2 Screens (web)
| Route | Screen | Key behaviors |
|---|---|---|
| `/` | Landing | Value prop, how it works (3 steps), free-claim honesty statement, FAQ, trust signals (security, no SSN collected) |
| `/signup`, `/login` | Clerk auth | Passkey first, email OTP fallback, Turnstile |
| `/onboarding/*` | Profile wizard (5 steps: name, other names, addresses, employers/banks, review) | Autosave per step; progress bar; completeness score; skip allowed except legal name + ≥1 address |
| `/scan/:jobId` | Scanning progress | Polls `GET /v1/scans/:id` every 1.5 s, max 60 s, then "We'll email you" |
| `/dashboard` | Home | "At least $X found", matches by state, open settlements, claims in progress, profile completeness nudge |
| `/matches` | Match list | Filters: state, tier, category, verdict; sort by amount, score |
| `/matches/:id` | Match detail | Evidence panel, "This is mine / Not mine / Not sure", free-claim disclosure, unlock CTA or full detail + "Start claim" |
| `/verify` | Identity verification | Stripe Identity embedded flow; return handling |
| `/claims` | Claims list | Status chips, next action |
| `/claims/:id` | Claim guide | State checklist, copy-to-clipboard fields, official link, "I submitted it" with claim ID, timeline of events |
| `/settlements` | Settlements feed | Ranked list, deadline badges, payout estimates |
| `/settlements/:slug` | Settlement detail | Summary, questionnaire, eligibility result, proof guidance, official claim link |
| `/other-places` | Federal & other sources | Checklist with deep links |
| `/family` | Family management | Invites, member status (verified/pending) — members' match details are never visible to other members |
| `/settings/*` | Profile, notifications, billing (Stripe portal), privacy (export, delete) | — |
| `/admin/*` | Admin console | Role-gated (§15) |

### 13.3 Copy rules (enforced by copy lint, §17.6)
- Use: "possible match", "may be eligible", "at least $X", "claim directly with the state for free".
- Banned: "guaranteed", "you are owed", "free money", "government approved", "act now or lose it" (unless an actual deadline exists, then state the date).

### 13.4 Notification templates (Postmark templates, versioned in repo)
| Template | Trigger | Channel |
|---|---|---|
| `scan_complete` | First scan finished | email |
| `new_matches` | New/changed matches after rematch (batched daily) | email, in-app |
| `monthly_digest` | Free users, 1st of month | email |
| `claim_reminder_*` | §11.3 schedule | email, SMS (Plus, opted in) |
| `settlement_deadline` | −14/−3/−1 days | email, SMS |
| `family_invite` | Invite sent | email |
| `idv_result` | Verification completed/failed | email |
| `account_deletion_confirm` | Deletion requested/completed | email |

### 13.5 Empty and edge states
- **No matches:** "No matches in the {N} states we can search directly yet. Here's how to check the others →" (deep links) + "We'll keep watching."
- **Common name (capped):** "Your name is common, so add a past street address to sharpen results."
- **Record gone:** explain neutrally; do not imply fraud.
- **IDV name mismatch:** route to support, never auto-reveal.

---

## 14. API specification

Base: `https://api.moneyback.example/v1`. JSON only. Auth: `Authorization: Bearer <Clerk session JWT>`. Errors follow RFC 9457 Problem Details. All list endpoints are cursor-paginated (`?cursor=&limit=`, max 100). Idempotency: `Idempotency-Key` header required on POSTs that create resources; stored 24 h in Redis.

### 14.1 Endpoints (user)

| Method | Path | Purpose |
|---|---|---|
| GET | `/me` | Current user, plan, idv_status, flags |
| GET/PUT | `/me/profile` | Read/update profile (birth year/month, nationwide toggle) |
| POST/PATCH/DELETE | `/me/profile/names[/:id]` | Manage names |
| POST/PATCH/DELETE | `/me/profile/addresses[/:id]` | Manage addresses |
| POST/PATCH/DELETE | `/me/profile/entities[/:id]` | Manage employers/banks |
| POST | `/scans` | Start scan → `{scan_id}` (rate limit: 10/hour/user) |
| GET | `/scans/:id` | Status + summary |
| GET | `/matches` | List (redacted per BR2) |
| GET | `/matches/:id` | Detail (redacted per BR2) |
| POST | `/matches/:id/verdict` | `{verdict: mine|not_mine|unsure}` |
| POST | `/matches/:id/unlock` | Consume free full claim (BR2) |
| GET | `/settlements` | Ranked feed |
| GET | `/settlements/:slug` | Detail + criteria questions |
| POST | `/settlements/:slug/answers` | Submit answers → eligibility result |
| GET | `/claims`, `/claims/:id` | Claims + events |
| POST | `/claims` | Start claim `{kind, match_id|settlement_id}` |
| POST | `/claims/:id/transition` | `{to_status, external_claim_ref?, amount_paid_cents?, note?}` |
| POST | `/claims/:id/proof-upload-url` | Presigned S3 PUT (5 MB max, PDF/JPG/PNG) |
| GET | `/state-rules/:state` | Claim checklist info |
| POST | `/idv/session` | Create Stripe Identity session |
| POST | `/billing/checkout` | Stripe Checkout session |
| POST | `/billing/portal` | Stripe Customer Portal session |
| GET/PUT | `/me/notification-prefs` | Prefs |
| POST | `/me/consents` | Record consent |
| POST | `/family/invites`, DELETE `/family/invites/:id`, POST `/family/invites/accept` | Family |
| POST | `/me/export` | Async data export → emailed link (expires 24 h) |
| POST | `/me/delete` | Request account deletion |

### 14.2 Webhooks (inbound)
- `POST /webhooks/stripe` — signature verified; idempotent via `stripe_events`. Handles `checkout.session.completed`, `customer.subscription.*`, `invoice.payment_failed`, `identity.verification_session.*`.
- `POST /webhooks/clerk` — Svix signature verified; `user.created`, `user.deleted`.
- `POST /webhooks/twilio` — inbound STOP/HELP.

### 14.3 Redaction contract (GET /matches)
Free or unverified:
```json
{ "id": "…", "state": "CA", "tier": "likely", "property_type": "payroll",
  "value_display": "$100–$500", "holder_name": null, "source_property_id": null,
  "record_url": null, "evidence": {"explain": ["Exact name match", "ZIP matches a past address"]},
  "locked": true, "free_claim_disclosure": true }
```
Unlocked: all fields populated, `locked: false`. **Redaction happens in the API serializer, never in the frontend.** Contract test asserts locked responses contain no holder/ID/exact amount.

### 14.4 Admin endpoints (`/v1/admin/*`, role ops/support/admin, MFA required)
Sources & runs (list, approve `needs_review`, rollback), manual file upload (presigned), settlements CRUD + publish, state_rules edit, user lookup (support — every view audited), match quality metrics, feature flags.

### 14.5 Rate limits (Redis token bucket)
| Scope | Limit |
|---|---|
| Unauthenticated per IP | 60 req/min |
| Authenticated per user | 300 req/min |
| `POST /scans` | 10/hour/user |
| `POST /idv/session` | 5/day/user |
| Admin user lookup | 100/hour/staff user |

---

## 15. Admin console (internal ops)

| Module | Capabilities | Guardrails |
|---|---|---|
| **Sources** | View `data_sources`, status, last run, legal basis; trigger acquire; manual upload; edit cadence | Cannot activate a source unless `legal_approved` is true |
| **Ingestion runs** | Validation report, row/value deltas, sample rejected rows (masked), approve `needs_review`, rollback to `_prev` partition | Approve/rollback require `ops` + reason, audited |
| **Settlements** | Draft queue, side-by-side view (official text vs extracted JSON), edit criteria, set policy, publish/withdraw | Publishing requires a reviewer different from the creator for LLM drafts (four-eyes) |
| **State rules** | Edit checklists, portal URLs, fee rules | `success_fee_allowed` toggle requires `admin` + `legal_review_ref` |
| **Match quality** | Precision by tier from verdicts, by state, by feature bucket; common-name cap rate | Read-only, aggregates only |
| **Support** | User lookup by email; view profile, matches (masked by default, "reveal" is audited), claims; resend emails; trigger rescan | Every view and reveal is written to `audit_log`; no impersonation login |
| **Flags** | Toggle server-side flags | `admin` only, audited |

---

## 16. Security, privacy, and abuse prevention

### 16.1 Standards
- Target **OWASP ASVS 4.0 Level 2** for the API and web app.
- Prepare for **SOC 2 Type I** by month 9 (Vanta or Drata for evidence collection).
- Third-party penetration test before public launch and annually thereafter.

### 16.2 Data classification
| Class | Examples | Controls |
|---|---|---|
| **P0 – Never stored** | SSN, full DOB, bank account numbers, ID images | Not collected (R7, R8) |
| **P1 – Sensitive personal** | Names, addresses, birth year/month, employers, claim proofs | RDS encryption (KMS), TLS 1.2+, access via API only, field-level encryption for `paid_proof_s3_key` objects, masked in admin by default |
| **P2 – Public records** | `property_records` | Encrypted at rest; still treated as sensitive because combining with profiles creates personal data |
| **P3 – Operational** | Logs, metrics | **No PII in logs** — structured logging with an allowlist of fields; Sentry `before_send` scrubber |

### 16.3 Application security
- Auth: Clerk sessions (short-lived JWT, rotated); admin roles require MFA (enforced in Clerk + checked in API via session claims).
- Authorization: every query scoped by `user_id` from the token; repository layer enforces ownership. Automated tests for IDOR on every `/:id` endpoint.
- Input validation: Pydantic models with strict types and length limits; Zod on the client mirrors but never replaces server validation.
- CSRF: API is token-based (no cookies for API auth). Next.js server actions not used for mutations to the API.
- Headers: strict CSP (nonce-based), HSTS (preload), `X-Content-Type-Options`, `Referrer-Policy: strict-origin-when-cross-origin`, `Permissions-Policy` minimal.
- Secrets: AWS Secrets Manager; never in env files committed to git; `gitleaks` in CI.
- Dependencies: Dependabot + `pip-audit` + `pnpm audit` in CI; block on critical.
- Uploads: presigned S3 PUT with content-type and size conditions; virus scan via ClamAV Lambda before the file becomes readable; KMS encryption.

### 16.4 Infrastructure security
- Private subnets for RDS, ElastiCache, ECS tasks; only ALB public. Security groups least-privilege.
- IAM roles per service, no long-lived keys. S3 buckets block public access; raw bucket Object Lock.
- RDS: Multi-AZ, encrypted, automated backups with 14-day PITR, deletion protection.
- CloudTrail + GuardDuty enabled. AWS Config rules for drift.

### 16.5 Abuse and fraud prevention
| Threat | Mitigation |
|---|---|
| Fraudster uses the app to find someone else's money | Self-search only (R6); full detail requires IDV with name matching the profile (BR3); family requires invitee's own IDV |
| Mass account creation / scraping our matched data | Turnstile on signup + scan; rate limits; scan results only for own profile; anomaly alert on > 20 profile name changes/day |
| Account takeover | Passkeys, Clerk bot/breach detection, email notice on new device login and on profile name changes |
| Phishing impersonating us | DMARC `p=reject`, SPF, DKIM; we never ask for SSN by email/SMS (stated in every email footer) |
| Insider misuse | Masked admin views, audited reveals, quarterly access review |

### 16.6 Retention and deletion
| Data | Retention |
|---|---|
| Account + profile + matches + claims | Until deletion request; hard-deleted within 30 days (cascade), plus Stripe customer deletion via API, Clerk user deletion, PostHog person deletion |
| Claim proof uploads | Auto-delete 90 days after claim reaches `paid`/`denied` (S3 lifecycle + DB nulling job) |
| Raw source files | 1 year (Object Lock) then delete |
| Previous state partitions | 7 days |
| Audit log | 7 years (contains IDs, not P1 content) |
| Backups | 14 days PITR; deleted users disappear from backups as they age out (documented in privacy policy) |
| Application logs | 30 days |

---

## 17. Harness: testing, evaluation, synthetic data, dev tooling

> "Harness" = everything that lets us (and Claude Code) build safely and prove the system behaves correctly.

### 17.1 Test pyramid and coverage gates
| Layer | Tooling | Gate |
|---|---|---|
| Unit (Python) | pytest, hypothesis (property tests for normalize/matching) | ≥ 90% line coverage on `mb_core` |
| Unit (TS) | Vitest + Testing Library | ≥ 80% on `apps/web/src/lib` and components with logic |
| Integration (API + DB) | pytest with Testcontainers Postgres/Redis | All endpoints have happy-path + auth + IDOR tests |
| Source adapter contracts | Fixture files per adapter + column contracts | Every adapter |
| E2E | Playwright against docker-compose stack with seeded synthetic data | J1–J6 journeys green |
| Accessibility | `@axe-core/playwright` on every route | 0 serious/critical violations |
| Load | k6 scripts for `/scans` and matching workers | p95 targets in §9.7, §19 |

### 17.2 Golden datasets (matching evaluation)
- `eval/matching/golden.jsonl` — **synthetic** profiles + synthetic property records with labels (`is_match`), built to include: nicknames, maiden names, typos, transposed names, common surnames, business vs person, moved addresses, conflicting middle initials.
- Minimum 2,000 labeled pairs; 30% positive.
- `make eval-matching` prints precision/recall per tier and per scenario tag; CI fails if `likely` precision < 0.95 or overall recall drops > 2 points vs `eval/baseline.json`.

### 17.3 LLM extraction evaluation
- `eval/settlements/` — 30 settlement notices (public court documents) with hand-labeled expected JSON.
- Metrics: schema validity (must be 100%), deadline exact-match (≥ 97%), criteria field-level F1 (≥ 0.90).
- Run on every prompt or model change: `make eval-settlements`. Results stored in `eval/results/{date}.json`.

### 17.4 Synthetic data (NO real PII in dev, test, or staging)
- `tools/synth/` generates: users/profiles (Faker, seeded), property record files in each adapter's real column layout, settlements.
- Staging uses synthetic records only, except one-time validation runs on real public files in an isolated, access-restricted account with no user data.
- Pre-commit hook + CI check (`tools/pii_guard.py`) scans fixtures for patterns resembling SSNs, real emails outside `@example.com`, and phone numbers outside the 555 test range.

### 17.5 Developer commands (Makefile)
```
make setup            # install uv, pnpm deps, pre-commit hooks
make up               # docker compose up (postgres, redis, minio, mailpit)
make migrate          # alembic upgrade head
make seed             # synthetic users, records (CA/NY/TX layouts), settlements
make dev              # API (uvicorn --reload) + workers + web (next dev)
make test             # all unit + integration
make e2e              # playwright
make lint             # ruff, mypy --strict, eslint, tsc --noEmit, copy-lint
make eval-matching    # golden set evaluation
make eval-settlements # LLM extraction eval (needs ANTHROPIC_API_KEY)
make openapi          # export schema + regenerate TS client
make ingest SOURCE=CA_SCO FILE=path  # run pipeline locally on a file
```

### 17.6 Copy lint
`tools/copy_lint.py` scans `apps/web/src/**/*.{ts,tsx,mdx}` and `services/api/**/templates/**` for banned phrases (§13.3) and asserts `FreeClaimDisclosure` is rendered on match and paywall components (static check + E2E).

### 17.7 CI pipeline (GitHub Actions)
1. `lint` → 2. `unit` → 3. `integration` (Testcontainers) → 4. `eval-matching` → 5. `build` (Docker images, Next.js) → 6. `e2e` (compose) → 7. `security` (gitleaks, pip-audit, pnpm audit, Trivy image scan) → 8. on `main`: deploy to staging → smoke tests → manual approval → production.

---

## 18. Infrastructure, environments, deployment

### 18.1 Environments
| Env | Purpose | Data |
|---|---|---|
| `local` | Docker Compose | Synthetic |
| `preview` | Vercel preview per PR (web only, points at staging API) | Synthetic |
| `staging` | Full AWS stack, smaller sizes | Synthetic |
| `production` | Full AWS stack, Multi-AZ | Real |

### 18.2 Sizing (production start; scale by metrics)
| Resource | Start |
|---|---|
| RDS PostgreSQL 16 | `db.r7g.xlarge`, 500 GB gp3, Multi-AZ, 1 read replica (analytics/admin) |
| ElastiCache Redis | `cache.t4g.medium`, 1 replica |
| ECS API | 2–6 tasks, 1 vCPU / 2 GB, autoscale on CPU 60% |
| ECS workers (default queue) | 2–10 tasks, 1 vCPU / 2 GB, autoscale on queue depth |
| ECS workers (ingest queue) | 0–2 tasks, 4 vCPU / 16 GB, scale from 0 |

### 18.3 Deployment
- Docker images built once per commit, tagged with git SHA, pushed to ECR, promoted across envs.
- DB migrations run as a one-off ECS task **before** new API tasks start; migrations must be backward compatible (expand → migrate → contract).
- ECS rolling deploy with health checks; automatic rollback on failed health checks.
- Web deploys via Vercel; production promotion gated on API deploy success.

### 18.4 Disaster recovery
- RPO 5 minutes (PITR), RTO 4 hours. Quarterly restore drill into an isolated account, documented in `docs/runbooks/restore.md`.
- Raw source files allow full rebuild of `property_records` from S3.

### 18.5 Repository layout
```
moneyback/
├── CLAUDE.md
├── BLUEPRINT.md
├── THIRD_PARTY_DATA.md
├── Makefile
├── docker-compose.yml
├── .github/workflows/
├── apps/
│   └── web/                      # Next.js 15 (public site, app, /admin)
│       ├── src/app/              # routes (§13.2)
│       ├── src/components/       # incl. FreeClaimDisclosure
│       ├── src/lib/api/          # generated OpenAPI client
│       └── tests/                # vitest + playwright
├── services/
│   ├── api/                      # FastAPI app
│   │   ├── mb_api/routers/
│   │   ├── mb_api/serializers/   # redaction lives here
│   │   ├── mb_api/deps/          # auth, rate limit, db session
│   │   └── tests/
│   ├── workers/                  # Celery app + tasks
│   │   ├── mb_workers/ingestion/adapters/   # one module per source
│   │   ├── mb_workers/matching/
│   │   ├── mb_workers/settlements/
│   │   ├── mb_workers/notifications/
│   │   ├── prompts/
│   │   └── tests/
│   └── core/                     # mb_core: shared domain (normalize, matching, claims FSM, rules, models)
│       ├── mb_core/
│       └── tests/
├── db/
│   └── migrations/               # Alembic
├── packages/
│   └── schemas/                  # JSON Schemas (settlement criteria, etc.)
├── eval/
│   ├── matching/
│   └── settlements/
├── tools/
│   ├── synth/
│   ├── copy_lint.py
│   └── pii_guard.py
├── infra/
│   └── terraform/                # modules: network, rds, redis, ecs, s3, kms, iam, monitoring
└── docs/
    ├── adr/
    └── runbooks/
```

---

## 19. Observability, SLOs, alerting

### 19.1 SLOs
| SLO | Target |
|---|---|
| API availability (non-5xx) | 99.9% monthly |
| API latency p95 (excluding scans) | < 300 ms |
| Scan completion p95 | < 10 s |
| Ingestion freshness: new state file detected → swapped | < 72 h (excluding `needs_review` wait) |
| Notification delivery (queued → sent) p95 | < 5 min (respecting quiet hours) |

### 19.2 Telemetry
- OpenTelemetry traces across web (server components) → API → Celery tasks (propagated trace context).
- Metrics: request rate/latency/errors per route; queue depth per queue; task duration/failures; ingestion rows/rejections; match counts by tier; LLM tokens/cost.
- Logs: JSON, PII-free allowlist, correlation via `trace_id`.

### 19.3 Alerts (PagerDuty or Grafana OnCall)
| Alert | Condition | Severity |
|---|---|---|
| API error rate | 5xx > 2% for 5 min | page |
| Scan backlog | queue depth > 1,000 for 10 min | page |
| Ingestion failure | run `failed` or schema drift | ticket + Slack |
| Ingestion `needs_review` | any | Slack to ops |
| Stripe webhook failures | > 5 in 15 min | page |
| Match precision drift | weekly `likely` precision from verdicts < 90% | ticket to matching owner |
| LLM cost spike | daily spend > 2× 7-day average | Slack |

---

## 20. Analytics and KPIs

Events (PostHog, pseudonymous `user_id` hash, **no PII properties**):
`signup_completed`, `onboarding_step_completed{step}`, `scan_started`, `scan_completed{match_count_bucket, states_count}`, `match_viewed{tier}`, `match_verdict{verdict, tier}`, `paywall_viewed`, `checkout_started`, `subscription_started{plan}`, `idv_completed{result}`, `claim_started{kind}`, `claim_status_changed{to}`, `settlement_answered{result}`, `invite_sent`, `account_deleted`.

| KPI | Definition | Initial target |
|---|---|---|
| Match rate | % of completed profiles with ≥ 1 `likely` match | ≥ 12% (1 in 7 baseline, adjusted for coverage) |
| Verified-match rate | % of viewed `likely` matches marked `mine` | ≥ 70% |
| Claim start rate | % of `mine` matches with a claim started | ≥ 50% |
| Self-reported submit rate | % of started claims reaching `submitted_by_user` | ≥ 60% |
| Paid rate | % of submitted reaching `paid` | track |
| Free → paid | % of users with ≥ 1 verified match who subscribe within 30 days | ≥ 4% |
| Monthly churn (Plus) | — | < 6% |
| $ recovered per paying user / year | user-reported | > 10× annual price |

---

## 21. Build phases with Definition of Done

Each phase ends with a demoable build, green CI, and updated docs. Claude Code should complete phases **in order** and not start the next phase until the DoD checklist passes.

### Phase 0 — Foundations (≈ 1 week)
- Monorepo scaffold per §18.5; `make setup/up/migrate/seed/dev/test/lint` working.
- Docker Compose stack (postgres with extensions, redis, minio, mailpit).
- FastAPI skeleton with health check `/healthz`, OpenAPI export, Problem Details errors, structured logging, Sentry hooks (no-op locally).
- Next.js skeleton with Tailwind + shadcn/ui, generated API client, Clerk integration (dev instance).
- Alembic baseline migration with all tables in §8 (property_records partitions for CA, NY, TX plus a helper to add states).
- CI workflow running lint + unit + integration.
- Synthetic data generator v1 and `pii_guard`.

**DoD:** fresh clone → `make setup && make up && make migrate && make seed && make dev` works; CI green; `/healthz` returns 200; login works locally.

### Phase 1 — MVP core (≈ 6–8 weeks)
1. `mb_core.normalize` + property tests.
2. Ingestion pipeline (§7.2) with adapters: `CA_SCO` (bulk download), `NY_OSC` (SFTP/manual), `TX_CPA` (manual upload). Validation, staging, swap, rollback.
3. Profile API + onboarding wizard.
4. Matching engine (§9) + scan jobs + golden-set eval in CI.
5. Matches UI with evidence, verdicts, redaction (§14.3), free-claim disclosure.
6. Stripe Identity + BR2/BR3 unlock logic.
7. Stripe Billing (Plus monthly/annual), Customer Portal, webhooks with idempotency.
8. Claims state machine (§11) + claim guide UI using `state_rules` for CA, NY, TX.
9. Settlements: manual entry in admin (no LLM yet), questionnaire, eligibility engine, feed, 20 settlements seeded (synthetic in dev).
10. Notifications: email via Postmark (scan_complete, new_matches, claim reminders, deadlines).
11. Admin: sources, runs, settlements, state rules, support lookup (audited).
12. "Other places to check" page with deep links for all remaining states and federal sources.
13. Privacy: export + delete flows.
14. Copy lint, accessibility checks, E2E for J1–J4 and J6.

**DoD:** E2E green; `likely` precision ≥ 0.95 on golden set; scan p95 < 10 s with 50M synthetic records loaded; security checklist §16.3 items implemented; runbooks for ingestion and rollback written.

### Phase 2 — Coverage and automation (≈ 6 weeks)
- 15 additional state adapters (prioritized by population and data availability).
- LLM settlement extraction + review queue + four-eyes publishing + eval harness (§17.3).
- Family plan (§3.2 J5) with invites and per-member IDV.
- SMS via Twilio (opt-in, quiet hours, STOP/HELP).
- Monthly digest for Free users; daily batching for new-match emails.
- Match quality dashboard from verdicts.

**DoD:** ≥ 18 states ingested; settlement extraction eval meets §17.3 targets; SMS compliance tests pass; family E2E green.

### Phase 3 — B2B embed and mobile (≈ 8 weeks)
- Partner API: API keys per partner, OAuth client credentials, scoped tenants (`partners`, `partner_users` tables), webhooks to partners (`match.found`, `claim.status_changed`), white-label theming.
- Embeddable web widget (iframe + postMessage, or a hosted page with partner theming).
- Partner admin and usage-based billing via Stripe metered prices.
- Expo React Native app reusing the API client.
- Optional Plaid integration to suggest banks/employers for the profile (user-consented, read-only).

**DoD:** sandbox partner can create users, run scans, and receive webhooks end to end; tenant isolation tests pass; mobile app passes store review checklists.

### Phase 4 — Expansion (later)
- Email-receipt reading (requires Google restricted-scope verification and annual CASA assessment) for settlement proof discovery.
- More "money owed" categories (e.g., deposits, refunds, benefits) — each requires its own legal review.
- Success fees in states where counsel approves (BR8).

---

## 22. Pre-launch gates (must all be ✅ before public launch)

### Legal (qualified counsel)
- [ ] Review of positioning (assistant vs finder/filer) in every state we market to.
- [ ] Terms of Service, Privacy Policy, cookie notice, SMS terms.
- [ ] Per-source review of `legal_basis` for each ingested dataset and its terms.
- [ ] Review of paywall + disclosure copy (R2, BR1) and marketing claims (R14, R15).
- [ ] Settlement guidance review (no legal advice; third-party policies).
- [ ] Trademark clearance for the product name.

### Security
- [ ] Third-party penetration test; all high/critical fixed.
- [ ] ASVS L2 self-assessment documented.
- [ ] Incident response plan and breach notification runbook (state notification laws).
- [ ] Access review; admin MFA enforced; audit log verified.

### Operations
- [ ] Ingestion runbook, rollback drill completed.
- [ ] Restore drill completed (§18.4).
- [ ] Support playbooks: IDV mismatch, wrong match, deletion requests, scam reports.
- [ ] On-call rotation and alert routing tested.

### Product
- [ ] KPI dashboards live.
- [ ] 200-person beta completed; match rate and verified-match rate measured (§20).

---

## 23. Appendices

### A. Example `state_rules` seed (YAML → loaded by `make seed`)
> Values below are **placeholders for structure**. Ops must verify every value against the official state source and record `legal_review_ref` before production.

```yaml
- state: CA
  claim_online: true
  claim_portal_url: "https://claimit.ca.gov"
  typical_processing_days: 90          # VERIFY
  documents_required: ["photo_id", "proof_of_address_at_time"]
  success_fee_allowed: false
  notes: "Investigators must use a full-disclosure contract; claiming directly is free."
- state: IL
  success_fee_allowed: false
  fee_cap_pct: 10.00                    # finder fee cap per IL Treasurer guidance — VERIFY
  finder_registration_required: true    # IL licenses finders
- state: NC
  success_fee_allowed: false
  finder_registration_required: true    # annual registration with $100 fee — VERIFY current amount
```

### B. Matching pseudocode

```python
def scan_profile(profile: Profile, states: list[str]) -> list[MatchOut]:
    variants = expand_name_variants(profile.names)  # legal, former, nicknames
    results: dict[tuple[str, str], MatchOut] = {}
    for state in states:
        for v in variants:
            candidates = block_candidates(state, v)  # §9.3, capped
            for rec in candidates:
                feats = compute_features(v, profile, rec)  # §9.4
                if fails_hard_rules(feats, v, rec):  # §9.5
                    continue
                score = weighted_score(feats)
                tier = tier_for(score)
                if tier is None:
                    continue
                key = (rec.state, rec.source_property_id)
                if key not in results or results[key].score < score:
                    results[key] = MatchOut(rec, score, tier, evidence(feats, v))
    return list(results.values())
```

`upsert_matches()` then: insert new, update `last_seen_at`/score on existing, mark `gone` for previously active matches in reloaded states that no longer appear, and never resurrect matches the user marked `not_mine`.

### C. Environment variables

| Var | Service | Notes |
|---|---|---|
| `DATABASE_URL` | api, workers | Secrets Manager |
| `REDIS_URL` | api, workers | |
| `S3_BUCKET_RAW`, `S3_BUCKET_UPLOADS`, `S3_BUCKET_EXPORTS` | api, workers | |
| `KMS_KEY_ID` | api, workers | |
| `CLERK_SECRET_KEY`, `CLERK_JWT_ISSUER`, `NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY` | api, web | |
| `STRIPE_SECRET_KEY`, `STRIPE_WEBHOOK_SECRET`, `STRIPE_PRICE_*` | api | |
| `POSTMARK_SERVER_TOKEN`, `POSTMARK_MESSAGE_STREAM_TX`, `POSTMARK_MESSAGE_STREAM_MKT` | workers | |
| `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, `TWILIO_MESSAGING_SERVICE_SID` | workers | Phase 2 |
| `ANTHROPIC_API_KEY`, `LLM_MODEL` | workers | Phase 2 |
| `COURTLISTENER_API_TOKEN` | workers | Phase 2 |
| `TURNSTILE_SECRET_KEY`, `NEXT_PUBLIC_TURNSTILE_SITE_KEY` | api, web | |
| `SENTRY_DSN`, `OTEL_EXPORTER_OTLP_ENDPOINT` | all | |
| `POSTHOG_KEY` | web | |
| `NY_OSC_SFTP_*` | workers | Provided after file request approval |
| `MATCHER_VERSION` | — | Constant in code, not env |

### D. Glossary
- **Unclaimed property:** money or assets a business couldn't return to the owner, turned over to a state after a dormancy period (escheatment).
- **Holder:** the business that reported the property (bank, employer, insurer).
- **Finder / heir finder / investigator:** someone who locates unclaimed property for a fee; regulated in many states.
- **Settlement administrator:** company appointed by the court to run class-action claims.
- **Third-party filer (TPF):** a company that files settlement claims for class members.
- **IDV:** identity verification.
- **Blocking:** narrowing candidate records by cheap keys before expensive scoring.

---

*End of blueprint. Changes to this document go through pull requests; record major decisions as ADRs in `docs/adr/`.*
