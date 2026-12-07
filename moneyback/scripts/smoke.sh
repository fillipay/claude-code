#!/usr/bin/env bash
# End-to-end smoke: boot API + Celery worker + production web build against a throwaway
# database (synthetic data only), run the Playwright journeys, tear everything down.
#
# Needs: Postgres 16 and Redis reachable (docker compose up -d, or CI service containers),
# uv, pnpm, and a Playwright Chromium.
#
#   SMOKE_DATABASE_URL  default postgresql+psycopg://mb:mb@localhost:5432/moneyback_smoke  (DROPPED + recreated)
#   SMOKE_REDIS_URL     default redis://localhost:6379/14  (FLUSHED)
#   API_PORT / WEB_PORT default 8100 / 3100
#   SMOKE_EAGER=1       run Celery tasks in-process instead of starting a worker
#   SMOKE_SKIP_BUILD=1  reuse an existing apps/web/.next build
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

API_PORT="${API_PORT:-8100}"
WEB_PORT="${WEB_PORT:-3100}"
SMOKE_DATABASE_URL="${SMOKE_DATABASE_URL:-postgresql+psycopg://mb:mb@localhost:5432/moneyback_smoke}"
SMOKE_REDIS_URL="${SMOKE_REDIS_URL:-redis://localhost:6379/14}"
WORK="$(mktemp -d -t mb-smoke-XXXXXX)"
LOGS="$WORK/logs"
mkdir -p "$LOGS"
PIDS=()

cleanup() {
  local code=$?
  for pid in "${PIDS[@]:-}"; do
    [ -n "$pid" ] && kill "$pid" 2>/dev/null || true
  done
  wait 2>/dev/null || true
  if [ "$code" -ne 0 ]; then
    echo "smoke: FAILED (exit $code). Last log lines:" >&2
    for f in "$LOGS"/*.log; do
      [ -f "$f" ] || continue
      echo "---- $(basename "$f") ----" >&2
      tail -n 40 "$f" >&2
    done
  fi
  rm -rf "$WORK"
  exit "$code"
}
trap cleanup EXIT INT TERM

export ENV=local
export DATABASE_URL="$SMOKE_DATABASE_URL"
export REDIS_URL="$SMOKE_REDIS_URL"
export AUTH_MODE=dev
export DEV_JWT_SECRET="smoke-only-not-a-secret"
export HMAC_KEY="smoke-only-not-a-secret"
export IDV_PROVIDER=fake
export BILLING_PROVIDER=fake
export EMAIL_PROVIDER=outbox
export STORAGE_BACKEND=local
export STORAGE_LOCAL_ROOT="$WORK/storage"
export TURNSTILE_SECRET_KEY=""
export WEB_BASE_URL="http://localhost:$WEB_PORT"
export CORS_ORIGINS="[\"http://localhost:$WEB_PORT\"]"
export CELERY_EAGER="${SMOKE_EAGER:+true}"
export CELERY_EAGER="${CELERY_EAGER:-false}"
export NEXT_TELEMETRY_DISABLED=1

wait_for() { # url name seconds
  local url=$1 name=$2 secs=${3:-60}
  for _ in $(seq 1 "$secs"); do
    if curl -fsS -o /dev/null "$url"; then echo "smoke: $name is up"; return 0; fi
    sleep 1
  done
  echo "smoke: $name did not come up at $url" >&2
  return 1
}

echo "smoke: recreating database and flushing redis"
uv run python - <<'PY'
import os
import redis
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

url = make_url(os.environ["DATABASE_URL"])
name = url.database
assert name and "smoke" in name, "refusing to drop a database whose name lacks 'smoke'"
admin = create_engine(url.set(database="postgres"), isolation_level="AUTOCOMMIT")
with admin.connect() as c:
    c.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
    c.execute(text(f'CREATE DATABASE "{name}"'))
redis.Redis.from_url(os.environ["REDIS_URL"]).flushdb()
PY

echo "smoke: migrating and seeding synthetic data"
uv run alembic upgrade head > "$LOGS/migrate.log" 2>&1
uv run python -m tools.seed --rows "${SEED_ROWS:-1500}" > "$LOGS/seed.log" 2>&1

echo "smoke: starting API on :$API_PORT"
uv run uvicorn mb_api.main:app --port "$API_PORT" > "$LOGS/api.log" 2>&1 &
PIDS+=($!)

if [ "$CELERY_EAGER" != "true" ]; then
  echo "smoke: starting Celery worker"
  uv run celery -A mb_workers.celery_app worker -Q default,ingest --concurrency=2 --loglevel=INFO > "$LOGS/worker.log" 2>&1 &
  PIDS+=($!)
fi

cd apps/web
export NEXT_PUBLIC_API_BASE_URL="http://localhost:$API_PORT"
if [ -z "${SMOKE_SKIP_BUILD:-}" ]; then
  echo "smoke: building web"
  pnpm build > "$LOGS/web-build.log" 2>&1
fi
echo "smoke: starting web on :$WEB_PORT"
pnpm exec next start -p "$WEB_PORT" > "$LOGS/web.log" 2>&1 &
PIDS+=($!)

wait_for "http://localhost:$API_PORT/v1/healthz" api 60
wait_for "http://localhost:$WEB_PORT/" web 60

echo "smoke: running Playwright journeys"
WEB_BASE_URL="http://localhost:$WEB_PORT" pnpm exec playwright test --trace off "$@"
echo "smoke: PASSED"
