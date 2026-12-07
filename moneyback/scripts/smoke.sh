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
# Job control: every background job gets its own process group, so cleanup can stop the whole
# tree (uvicorn, celery prefork children, next-server), not just the uv/pnpm wrappers.
set -m

cleanup() {
  local code=$?
  for pid in "${PIDS[@]:-}"; do
    [ -n "$pid" ] && kill -TERM -- "-$pid" 2>/dev/null || true
  done
  for _ in 1 2 3 4 5 6 7 8 9 10; do
    alive=0
    for pid in "${PIDS[@]:-}"; do [ -n "$pid" ] && kill -0 -- "-$pid" 2>/dev/null && alive=1; done
    [ "$alive" = 0 ] && break
    sleep 0.5
  done
  for pid in "${PIDS[@]:-}"; do
    [ -n "$pid" ] && kill -KILL -- "-$pid" 2>/dev/null || true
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

wait_for() { # url name pid seconds
  local url=$1 name=$2 pid=$3 secs=${4:-60}
  for _ in $(seq 1 "$secs"); do
    if ! kill -0 "$pid" 2>/dev/null; then echo "smoke: $name exited during startup" >&2; return 1; fi
    if curl -fsS -o /dev/null "$url"; then echo "smoke: $name is up"; return 0; fi
    sleep 1
  done
  echo "smoke: $name did not come up at $url" >&2
  return 1
}

port_free() { # fail fast: a stale server on the port would make us test the wrong code
  if (exec 3<>"/dev/tcp/127.0.0.1/$1") 2>/dev/null; then
    echo "smoke: port $1 is already in use; stop that process or set API_PORT/WEB_PORT" >&2
    return 1
  fi
}
port_free "$API_PORT"
port_free "$WEB_PORT"

echo "smoke: recreating database and flushing redis"
uv run python - <<'PY'
import os
import redis
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

url = make_url(os.environ["DATABASE_URL"])
name = url.database
if not name or "smoke" not in name:  # explicit check: `assert` vanishes under python -O
    raise SystemExit(f"refusing to drop database {name!r}: its name must contain 'smoke'")
redis_db = int((os.environ["REDIS_URL"].rsplit("/", 1)[-1] or "0").split("?")[0])
if redis_db == 0:
    raise SystemExit("refusing to flush Redis db 0; point SMOKE_REDIS_URL at a scratch db")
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
API_PID=$!
PIDS+=("$API_PID")

if [ "$CELERY_EAGER" != "true" ]; then
  echo "smoke: starting Celery worker"
  uv run celery -A mb_workers.celery_app worker -Q default,ingest --concurrency=2 --loglevel=INFO > "$LOGS/worker.log" 2>&1 &
  PIDS+=($!)
fi

cd apps/web
export NEXT_PUBLIC_API_BASE_URL="http://localhost:$API_PORT"
# NEXT_PUBLIC_API_BASE_URL and the CSP connect-src are baked in at build time.
BUILT_FOR=".next/SMOKE_API_URL"
if [ -n "${SMOKE_SKIP_BUILD:-}" ] && [ "$(cat "$BUILT_FOR" 2>/dev/null)" != "$NEXT_PUBLIC_API_BASE_URL" ]; then
  echo "smoke: existing build targets '$(cat "$BUILT_FOR" 2>/dev/null || echo unknown)', rebuilding"
  SMOKE_SKIP_BUILD=
fi
if [ -z "${SMOKE_SKIP_BUILD:-}" ]; then
  echo "smoke: building web"
  pnpm build > "$LOGS/web-build.log" 2>&1
  echo "$NEXT_PUBLIC_API_BASE_URL" > "$BUILT_FOR"
fi
echo "smoke: starting web on :$WEB_PORT"
pnpm exec next start -p "$WEB_PORT" > "$LOGS/web.log" 2>&1 &
WEB_PID=$!
PIDS+=("$WEB_PID")

wait_for "http://localhost:$API_PORT/v1/healthz" api "$API_PID" 60
wait_for "http://localhost:$WEB_PORT/" web "$WEB_PID" 60

echo "smoke: running Playwright journeys"
WEB_BASE_URL="http://localhost:$WEB_PORT" pnpm exec playwright test --trace off "$@"
echo "smoke: PASSED"
