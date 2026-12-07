# ADR-0005: Offline substitutes for managed services in local/test

Status: accepted · Date: 2026-12-07

To make the full stack run and be smoke-testable without third-party accounts:

| Service | Production | Local/test |
|---|---|---|
| Clerk | JWKS-verified RS256 session JWT (`AUTH_MODE=clerk`) | HS256 dev tokens from `POST /v1/dev/login` (only `@example.com`; router not mounted outside local/test; `verify_token` refuses dev mode in staging/production) |
| Stripe Identity/Billing | HTTP API + signed webhooks | `fake` provider builds Stripe-shaped events and passes them through the **same** `handle_event` code |
| Postmark | HTTP API | `outbox` provider writes JSON files under `.data/outbox` |
| S3 | boto3 + KMS | local filesystem storage; presigned PUT replaced by a short-lived HMAC-signed PUT endpoint with the same size/type limits |
| Testcontainers | — | Docker is not available in the build sandbox; tests use `TEST_DATABASE_URL` (CI uses service containers) |

Unit/integration tests mock external HTTP with respx; no network calls.
