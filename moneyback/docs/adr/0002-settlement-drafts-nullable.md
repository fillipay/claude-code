# ADR-0002: Settlement drafts may be incomplete; publishing requires completeness

Status: accepted · Date: 2026-12-07

The blueprint made `claim_url`, `claim_deadline`, `deadline_tz`, `proof_required` NOT NULL, while the
extraction prompt may return `deadline_tz: null` and notices often lack fields. Columns are now
nullable, with a `published_complete` CHECK constraint and an API check in `publish`. The LLM output
has its own schema (`packages/schemas/settlement_extraction.schema.json`) that embeds the criteria
schema. Statuses `discovered` and `draft_failed` were added to the CHECK. `llm_calls` table added.
LLM drafts are never published automatically; four-eyes applies (creator ≠ reviewer).
