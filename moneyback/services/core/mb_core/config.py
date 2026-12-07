"""Runtime settings shared by API and workers. Values come from env / .env.local."""

from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=(".env", ".env.local"), extra="ignore")

    env: Literal["local", "test", "staging", "production"] = "local"
    database_url: str = "postgresql+psycopg://mb:mb@localhost:5432/moneyback"
    redis_url: str = "redis://localhost:6379/0"
    celery_eager: bool = False

    # Auth: 'clerk' verifies Clerk JWTs via JWKS; 'dev' accepts HS256 tokens minted by /v1/dev/login.
    auth_mode: Literal["clerk", "dev"] = "dev"
    dev_jwt_secret: str = Field(default="dev-only-not-a-secret-change-me-abcdefghij")
    clerk_jwt_issuer: str = ""
    clerk_jwks_url: str = ""
    clerk_webhook_secret: str = ""
    clerk_secret_key: str = ""

    hmac_key: str = Field(default="dev-only-hmac-key-change-me-abcdefghij")
    web_base_url: str = "http://localhost:3000"
    api_base_url: str = "http://localhost:8000"
    cors_origins: list[str] = ["http://localhost:3000"]

    # Providers: 'fake' implementations exist so the full stack runs offline.
    idv_provider: Literal["stripe", "fake"] = "fake"
    billing_provider: Literal["stripe", "fake"] = "fake"
    email_provider: Literal["postmark", "outbox"] = "outbox"
    stripe_secret_key: str = ""
    stripe_webhook_secret: str = "whsec_dev_only"  # noqa: S105 - dev placeholder
    stripe_price_plus_monthly: str = "price_plus_monthly"
    stripe_price_plus_annual: str = "price_plus_annual"
    stripe_price_family_monthly: str = "price_family_monthly"
    stripe_price_family_annual: str = "price_family_annual"
    postmark_server_token: str = ""
    postmark_message_stream_tx: str = "outbound"
    postmark_message_stream_mkt: str = "broadcast"
    email_from: str = "MoneyBack <hello@moneyback.example>"

    storage_backend: Literal["local", "s3"] = "local"
    storage_local_root: str = ".data/storage"
    s3_bucket_raw: str = "mb-raw"
    s3_bucket_uploads: str = "mb-uploads"
    s3_bucket_exports: str = "mb-exports"

    anthropic_api_key: str = ""
    llm_model: str = "claude-sonnet-5-5"
    turnstile_secret_key: str = ""
    sentry_dsn: str = ""

    scan_rate_per_hour: int = 10
    idv_rate_per_day: int = 5


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
