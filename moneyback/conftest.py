"""Shared pytest setup: a fresh migrated test database, eager Celery, test Redis DB.

Testcontainers needs Docker; when TEST_DATABASE_URL is set (CI service containers or a local
Postgres) we use it directly. See docs/adr/0005-test-infrastructure.md.
"""

from __future__ import annotations

import os

os.environ.setdefault("ENV", "test")
os.environ.setdefault("CELERY_EAGER", "true")
os.environ.setdefault("AUTH_MODE", "dev")
os.environ.setdefault("IDV_PROVIDER", "fake")
os.environ.setdefault("BILLING_PROVIDER", "fake")
os.environ.setdefault("EMAIL_PROVIDER", "outbox")
os.environ.setdefault("TURNSTILE_SECRET_KEY", "")
os.environ.setdefault("REDIS_URL", "redis://localhost:6379/15")
os.environ["DATABASE_URL"] = os.environ.get(
    "TEST_DATABASE_URL", "postgresql+psycopg://mb:mb@localhost:5432/moneyback_test"
)
os.environ.setdefault("STORAGE_LOCAL_ROOT", "/tmp/mb-test-storage")

import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
import redis
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

ROOT = Path(__file__).resolve().parent


@pytest.fixture(scope="session", autouse=True)
def _database() -> Iterator[None]:
    import os

    url = os.environ["DATABASE_URL"]
    eng = create_engine(url)
    with eng.begin() as c:
        c.execute(text("DROP SCHEMA public CASCADE; CREATE SCHEMA public;"))
    eng.dispose()
    subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=ROOT,
        check=True,
        env={**os.environ, "DATABASE_URL": url},
    )
    from mb_core.db.session import session_scope

    from tools.seed import seed_reference

    with session_scope() as s:
        seed_reference(s)
    yield


@pytest.fixture(autouse=True)
def _clean_redis() -> None:
    import os

    redis.Redis.from_url(os.environ["REDIS_URL"]).flushdb()


@pytest.fixture(scope="session")
def client() -> TestClient:
    from mb_api.main import create_app

    return TestClient(create_app())


class Api:
    def __init__(self, client: TestClient, token: str, user_id: str) -> None:
        self.c, self.token, self.user_id = client, token, user_id
        self._n = 0

    def h(self, **extra: str) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.token}", **extra}

    def idem(self) -> dict[str, str]:
        self._n += 1
        return self.h(**{"Idempotency-Key": f"k-{self.user_id}-{self._n}"})

    def get(self, path: str, **kw: Any) -> Any:
        return self.c.get(path, headers=self.h(), **kw)

    def post(self, path: str, json: Any = None, idem: bool = False, **kw: Any) -> Any:
        return self.c.post(path, json=json, headers=self.idem() if idem else self.h(), **kw)

    def put(self, path: str, json: Any = None, **kw: Any) -> Any:
        return self.c.put(path, json=json, headers=self.h(), **kw)

    def patch(self, path: str, json: Any = None) -> Any:
        return self.c.patch(path, json=json, headers=self.h())

    def delete(self, path: str) -> Any:
        return self.c.delete(path, headers=self.h())


_counter = {"n": 0}


@pytest.fixture
def make_user(client: TestClient):  # type: ignore[no-untyped-def]
    def _make(role: str = "user", mfa: bool = False, email: str | None = None) -> Api:
        _counter["n"] += 1
        email = email or f"user{_counter['n']}-{id(client) % 9999}@example.com"
        r = client.post("/v1/dev/login", json={"email": email, "role": role, "mfa": mfa})
        assert r.status_code == 200, r.text
        return Api(client, r.json()["token"], r.json()["user_id"])

    return _make


@pytest.fixture(scope="session")
def records() -> None:
    """Ingest small synthetic files once (CA/NY/TX) including the planted demo records."""
    import tempfile

    from mb_workers.ingestion.pipeline import ingest_file

    from tools.synth import generate as synth

    out = Path(tempfile.mkdtemp())
    for st, (code, _) in synth.STATES.items():
        res = ingest_file(code, synth.write_state_file(st, out, 300, 7))
        assert res.status == "swapped", res.report
