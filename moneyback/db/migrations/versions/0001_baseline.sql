-- Baseline schema (BLUEPRINT §8) with review amendments, see docs/adr/0001..0004.
CREATE EXTENSION IF NOT EXISTS pg_trgm;
CREATE EXTENSION IF NOT EXISTS unaccent;
CREATE EXTENSION IF NOT EXISTS fuzzystrmatch;
CREATE EXTENSION IF NOT EXISTS pgcrypto;
CREATE EXTENSION IF NOT EXISTS citext;  -- review fix: users.email is CITEXT

-- 8.1 Identity and profile -------------------------------------------------
CREATE TABLE families (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  owner_user_id UUID NOT NULL,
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
  family_id UUID REFERENCES families(id) ON DELETE SET NULL,
  idv_status TEXT NOT NULL DEFAULT 'none' CHECK (idv_status IN ('none','pending','verified','failed')),
  idv_verified_name TEXT,
  idv_provider_ref TEXT,
  free_full_claim_used BOOLEAN NOT NULL DEFAULT false,
  timezone TEXT NOT NULL DEFAULT 'America/New_York',
  deleted_requested_at TIMESTAMPTZ,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
ALTER TABLE families ADD CONSTRAINT families_owner_fk
  FOREIGN KEY (owner_user_id) REFERENCES users(id) ON DELETE CASCADE DEFERRABLE INITIALLY DEFERRED;

CREATE TABLE family_invites (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  family_id UUID NOT NULL REFERENCES families(id) ON DELETE CASCADE,
  email CITEXT NOT NULL,
  token_hash TEXT NOT NULL UNIQUE,
  status TEXT NOT NULL CHECK (status IN ('pending','accepted','revoked','expired')),
  expires_at TIMESTAMPTZ NOT NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE profiles (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id UUID UNIQUE NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  birth_year SMALLINT CHECK (birth_year BETWEEN 1900 AND 2100),
  birth_month SMALLINT CHECK (birth_month BETWEEN 1 AND 12),
  scan_nationwide BOOLEAN NOT NULL DEFAULT true,
  completeness_score SMALLINT NOT NULL DEFAULT 0,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE profile_names (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  profile_id UUID NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
  kind TEXT NOT NULL CHECK (kind IN ('legal','former','nickname','business')),
  first_name TEXT, middle_name TEXT, last_name TEXT NOT NULL, suffix TEXT,
  first_norm TEXT, middle_norm TEXT, last_norm TEXT, first_initial CHAR(1),
  last_phonetic TEXT,
  business_norm TEXT,
  former_verified BOOLEAN NOT NULL DEFAULT false,  -- ADR-0001: support-verified former name
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX ON profile_names (profile_id);

CREATE TABLE profile_addresses (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  profile_id UUID NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
  line1 TEXT, line2 TEXT, city TEXT NOT NULL, state CHAR(2) NOT NULL, postal_code TEXT,
  from_year SMALLINT, to_year SMALLINT,
  street_norm TEXT, city_norm TEXT, zip5 CHAR(5),
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX ON profile_addresses (profile_id);
CREATE INDEX ON profile_addresses (state);

CREATE TABLE profile_entities (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  profile_id UUID NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
  kind TEXT NOT NULL CHECK (kind IN ('employer','bank','brokerage','insurer','utility','other')),
  name TEXT NOT NULL,
  name_norm TEXT NOT NULL,
  from_year SMALLINT, to_year SMALLINT,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX ON profile_entities (profile_id);

CREATE TABLE consents (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  kind TEXT NOT NULL CHECK (kind IN ('terms','privacy','marketing_email','sms','family_scan')),
  version TEXT NOT NULL,
  granted BOOLEAN NOT NULL,
  ip_hash TEXT,  -- keyed HMAC, never plain sha256 (review fix)
  user_agent TEXT,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- 8.2 Sources and property records ----------------------------------------
CREATE TABLE data_sources (
  code TEXT PRIMARY KEY,
  state CHAR(2),
  kind TEXT NOT NULL CHECK (kind IN ('unclaimed_property','settlement','federal')),
  method TEXT NOT NULL CHECK (method IN ('bulk_download','sftp','manual_upload','api','deeplink_only')),
  status TEXT NOT NULL CHECK (status IN ('planned','requested','active','paused','deeplink_only')),
  name TEXT,
  legal_basis TEXT,
  legal_approved BOOLEAN NOT NULL DEFAULT false,
  terms_checked_at DATE,
  deeplink_template TEXT,
  cadence_cron TEXT,
  config JSONB NOT NULL DEFAULT '{}',
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  CONSTRAINT active_requires_legal CHECK (status <> 'active' OR (legal_approved AND legal_basis IS NOT NULL))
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
  approved_by UUID REFERENCES users(id) ON DELETE SET NULL,
  UNIQUE (source_code, file_sha256)
);

-- ADR-0004: partition by source_code (a state may have several sources).
CREATE TABLE property_records (
  id UUID NOT NULL DEFAULT gen_random_uuid(),
  state CHAR(2) NOT NULL,
  source_code TEXT NOT NULL,
  ingestion_run_id UUID NOT NULL,
  source_property_id TEXT NOT NULL,
  owner_type TEXT NOT NULL CHECK (owner_type IN ('person','business','unknown')),
  owner_raw TEXT NOT NULL,
  first_norm TEXT, middle_norm TEXT, last_norm TEXT, business_norm TEXT,
  first_initial CHAR(1), last_phonetic TEXT,
  co_owner_raw TEXT,
  street_norm TEXT, city_norm TEXT, addr_state CHAR(2), zip5 CHAR(5),
  holder_name TEXT, holder_norm TEXT,
  property_type TEXT NOT NULL,
  amount_cents BIGINT CHECK (amount_cents IS NULL OR amount_cents >= 0),
  amount_band TEXT,
  reported_year SMALLINT,
  record_url TEXT,
  PRIMARY KEY (source_code, id)
) PARTITION BY LIST (source_code);
CREATE UNIQUE INDEX ON property_records (source_code, source_property_id);
CREATE INDEX ON property_records (state, last_norm, first_initial);
CREATE INDEX ON property_records (state, last_phonetic, first_initial);
CREATE INDEX ON property_records (state, business_norm) WHERE owner_type = 'business';
CREATE INDEX ON property_records USING gin (last_norm gin_trgm_ops);
CREATE INDEX ON property_records USING gin (business_norm gin_trgm_ops) WHERE owner_type = 'business';  -- review fix: Block C

-- 8.3 Matching --------------------------------------------------------------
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
CREATE INDEX ON scan_jobs (profile_id, created_at DESC);

CREATE TABLE matches (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  profile_id UUID NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
  record_state CHAR(2) NOT NULL,
  source_code TEXT NOT NULL,                     -- ADR-0004
  record_id UUID NOT NULL,                       -- refreshed on every upsert (review fix #9)
  source_property_id TEXT NOT NULL,
  score NUMERIC(4,3) NOT NULL,
  tier TEXT NOT NULL CHECK (tier IN ('likely','possible')),
  evidence JSONB NOT NULL,
  matcher_version TEXT NOT NULL,
  user_verdict TEXT CHECK (user_verdict IN ('mine','not_mine','unsure')),
  verdict_at TIMESTAMPTZ,
  -- ADR-0003: 'dismissed' is a tombstone for not_mine (BR9) so rematches never resurrect it
  status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active','gone','claimed','dismissed')),
  unlocked_at TIMESTAMPTZ,
  first_seen_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  last_seen_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  UNIQUE (profile_id, source_code, source_property_id)
);
CREATE INDEX ON matches (profile_id, status);

-- 8.4 Settlements -----------------------------------------------------------
CREATE TABLE settlements (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  slug TEXT UNIQUE NOT NULL,
  title TEXT NOT NULL,
  defendant TEXT NOT NULL,
  court TEXT, case_number TEXT,
  administrator TEXT,
  official_url TEXT,
  claim_url TEXT,
  claim_deadline TIMESTAMPTZ,
  deadline_tz TEXT,
  fund_total_cents BIGINT,
  payout_estimate_text TEXT,
  proof_required TEXT CHECK (proof_required IN ('none','optional','required')),
  third_party_policy TEXT NOT NULL DEFAULT 'unknown' CHECK (third_party_policy IN ('user_must_file','tpf_allowed','unknown')),
  geography TEXT[] NOT NULL DEFAULT '{US}',
  status TEXT NOT NULL CHECK (status IN ('discovered','draft','draft_failed','in_review','published','closed','withdrawn')),
  criteria JSONB NOT NULL DEFAULT '{"logic":"all","criteria":[]}',
  criteria_version INT NOT NULL DEFAULT 1,
  extracted_by TEXT CHECK (extracted_by IN ('human','llm')),
  created_by UUID REFERENCES users(id) ON DELETE SET NULL,
  reviewed_by UUID REFERENCES users(id) ON DELETE SET NULL,
  reviewed_at TIMESTAMPTZ,
  source_text TEXT,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  -- review fix #8: drafts may be incomplete; publishing requires the user-facing fields
  CONSTRAINT published_complete CHECK (
    status NOT IN ('published','closed') OR (
      official_url IS NOT NULL AND claim_url IS NOT NULL AND claim_deadline IS NOT NULL
      AND deadline_tz IS NOT NULL AND proof_required IS NOT NULL AND reviewed_by IS NOT NULL))
);

CREATE TABLE settlement_answers (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  settlement_id UUID NOT NULL REFERENCES settlements(id) ON DELETE CASCADE,
  criteria_version INT NOT NULL,
  answers JSONB NOT NULL,
  result TEXT NOT NULL CHECK (result IN ('eligible','likely_proof_needed','not_eligible','incomplete')),
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  UNIQUE (user_id, settlement_id, criteria_version)
);

CREATE TABLE llm_calls (  -- review fix: referenced by §10.4 but undefined
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  purpose TEXT NOT NULL,
  model TEXT NOT NULL,
  prompt_version TEXT NOT NULL,
  input_tokens INT, output_tokens INT,
  cost_estimate_microusd BIGINT,
  settlement_id UUID REFERENCES settlements(id) ON DELETE SET NULL,
  ok BOOLEAN NOT NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- 8.5 Claims ------------------------------------------------------------------
CREATE TABLE claims (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  kind TEXT NOT NULL CHECK (kind IN ('property','settlement')),
  -- review fix #5: NO ACTION (checked at statement end) so account-deletion cascades succeed
  match_id UUID REFERENCES matches(id) ON DELETE NO ACTION,
  settlement_id UUID REFERENCES settlements(id),
  state CHAR(2),
  status TEXT NOT NULL CHECK (status IN ('started','preparing','ready','submitted_by_user','info_requested','approved','paid','denied','abandoned','expired')),
  status_entered_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  reminders_sent INT NOT NULL DEFAULT 0,
  checklist JSONB NOT NULL DEFAULT '{}',
  external_claim_ref TEXT,
  amount_expected_cents BIGINT,
  amount_paid_cents BIGINT CHECK (amount_paid_cents IS NULL OR amount_paid_cents >= 0),
  paid_proof_s3_key TEXT,
  next_reminder_at TIMESTAMPTZ,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  CHECK ((kind='property' AND match_id IS NOT NULL) OR (kind='settlement' AND settlement_id IS NOT NULL))
);
CREATE INDEX ON claims (user_id);
CREATE INDEX ON claims (next_reminder_at) WHERE next_reminder_at IS NOT NULL;
CREATE UNIQUE INDEX claims_one_open_per_match ON claims (user_id, match_id) WHERE match_id IS NOT NULL;
CREATE UNIQUE INDEX claims_one_open_per_settlement ON claims (user_id, settlement_id) WHERE settlement_id IS NOT NULL;

CREATE TABLE claim_events (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  claim_id UUID NOT NULL REFERENCES claims(id) ON DELETE CASCADE,
  from_status TEXT, to_status TEXT NOT NULL,
  actor TEXT NOT NULL CHECK (actor IN ('user','system','support')),
  actor_user_id UUID,
  note TEXT,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- 8.6 Rules, billing, notifications, audit -----------------------------------
CREATE TABLE state_rules (
  state CHAR(2) PRIMARY KEY,
  name TEXT,
  claim_online BOOLEAN NOT NULL DEFAULT false,
  claim_portal_url TEXT,
  search_url TEXT,
  typical_processing_days INT,
  documents_required JSONB NOT NULL DEFAULT '[]',
  success_fee_allowed BOOLEAN NOT NULL DEFAULT false,
  fee_cap_pct NUMERIC(5,2),
  finder_registration_required BOOLEAN,
  finder_wait_period_days INT,
  legal_review_ref TEXT,
  legal_reviewed_at DATE,
  notes TEXT,
  CONSTRAINT fee_requires_review CHECK (NOT success_fee_allowed OR legal_review_ref IS NOT NULL)
);

CREATE TABLE subscriptions (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  stripe_customer_id TEXT NOT NULL,
  stripe_subscription_id TEXT UNIQUE,
  plan TEXT NOT NULL CHECK (plan IN ('plus_monthly','plus_annual','family_monthly','family_annual')),
  status TEXT NOT NULL,
  current_period_end TIMESTAMPTZ,
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE stripe_events (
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
  provider_ref TEXT,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  UNIQUE (user_id, dedupe_key)
);
CREATE INDEX ON notifications (status, send_after);

CREATE TABLE notification_prefs (
  user_id UUID PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
  email_new_matches BOOLEAN NOT NULL DEFAULT true,
  email_deadlines BOOLEAN NOT NULL DEFAULT true,
  email_marketing BOOLEAN NOT NULL DEFAULT false,
  sms_enabled BOOLEAN NOT NULL DEFAULT false
);

CREATE TABLE audit_log (
  id BIGSERIAL PRIMARY KEY,
  actor_user_id UUID,
  actor_role TEXT,
  action TEXT NOT NULL,
  target_type TEXT, target_id TEXT,
  metadata JSONB,
  ip_hash TEXT,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
-- Append-only: enforced by trigger so it also holds for the owner role in dev.
CREATE FUNCTION audit_log_immutable() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN RAISE EXCEPTION 'audit_log is append-only'; END $$;
CREATE TRIGGER audit_log_no_update BEFORE UPDATE OR DELETE ON audit_log
  FOR EACH ROW EXECUTE FUNCTION audit_log_immutable();

CREATE TABLE feature_flags (
  key TEXT PRIMARY KEY,
  enabled BOOLEAN NOT NULL DEFAULT false,
  description TEXT,
  updated_by UUID,
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
INSERT INTO feature_flags (key, enabled, description) VALUES
  ('success_fee', false, 'BR8 success fees. Off until counsel sign-off per state.'),
  ('llm_extraction', false, 'Phase 2: LLM settlement extraction to draft (human review always required).'),
  ('sms', false, 'Phase 2: SMS reminders.');

CREATE TABLE metrics_public (
  key TEXT PRIMARY KEY,
  value BIGINT NOT NULL,
  as_of DATE NOT NULL
);

CREATE TABLE deletion_requests (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  user_ref TEXT NOT NULL,        -- opaque HMAC of user id; survives the user row
  requested_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  completed_at TIMESTAMPTZ,
  external_cleanup JSONB NOT NULL DEFAULT '{}'
);

CREATE TABLE data_exports (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  status TEXT NOT NULL CHECK (status IN ('queued','ready','expired','failed')),
  storage_key TEXT,
  token_hash TEXT,
  expires_at TIMESTAMPTZ,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
