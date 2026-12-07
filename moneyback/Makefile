SHELL := /bin/bash
export UV_SYSTEM_CERTS := 1
unexport UV_NATIVE_TLS
UV := uv run
PY_SRC := services/core/mb_core services/api/mb_api services/workers/mb_workers tools db/migrations/helpers.py eval/matching/run_eval.py
DATABASE_URL ?= postgresql+psycopg://mb:mb@localhost:5432/moneyback
export DATABASE_URL

.PHONY: setup up down migrate seed dev api worker beat web test test-core e2e smoke lint lint-py lint-web copy-lint pii eval-matching eval-settlements openapi ingest

setup:            ## install uv/pnpm deps and git hooks
	uv sync --python 3.12
	cd apps/web && pnpm install
	@echo "setup complete"

up:               ## docker compose (postgres, redis, minio, mailpit)
	docker compose up -d

down:
	docker compose down

migrate:
	$(UV) alembic upgrade head

seed:
	$(UV) python -m tools.seed --rows $${SEED_ROWS:-5000}

api:
	$(UV) uvicorn mb_api.main:app --reload --port 8000

worker:
	$(UV) celery -A mb_workers.celery_app worker -Q default,ingest --loglevel=INFO --concurrency=2

beat:
	$(UV) celery -A mb_workers.celery_app beat --loglevel=INFO

web:
	cd apps/web && pnpm dev

dev:              ## API + worker + beat + web
	@trap 'kill 0' EXIT; $(MAKE) api & $(MAKE) worker & $(MAKE) beat & $(MAKE) web & wait

test:             ## unit + integration (Python) + unit (web)
	$(UV) pytest --cov --cov-report=term
	@if [ -d apps/web/node_modules ]; then cd apps/web && pnpm test; fi

test-core:
	$(UV) pytest services/core/tests --cov --cov-report=term-missing

e2e:              ## Playwright against a running stack (see `make smoke`)
	cd apps/web && pnpm e2e

smoke:            ## boot the whole stack on throwaway DB and run the E2E smoke suite
	./scripts/smoke.sh

lint: lint-py copy-lint pii lint-web

lint-py:
	$(UV) ruff check .
	$(UV) ruff format --check .
	$(UV) mypy $(PY_SRC)

lint-web:
	@if [ -d apps/web/node_modules ]; then cd apps/web && pnpm lint && pnpm typecheck; fi

copy-lint:
	$(UV) python tools/copy_lint.py

pii:
	$(UV) python tools/pii_guard.py

eval-matching:
	$(UV) python eval/matching/run_eval.py

eval-settlements:  ## needs ANTHROPIC_API_KEY; runs the extraction eval over eval/settlements/*.txt
	$(UV) python eval/settlements/run_eval.py

openapi:
	$(UV) python -c "import json; from mb_api.main import app; print(json.dumps(app.openapi(), indent=2))" > packages/schemas/openapi.json
	cd apps/web && pnpm gen:api

ingest:
	$(UV) python -c "from pathlib import Path; from mb_workers.ingestion.pipeline import ingest_file; r = ingest_file('$(SOURCE)', Path('$(FILE)')); print(r.status, r.report.get('rows_loaded'))"
