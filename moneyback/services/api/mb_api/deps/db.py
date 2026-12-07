from __future__ import annotations

from collections.abc import Iterator

from mb_core.db.session import session_factory
from sqlalchemy.orm import Session


def get_db() -> Iterator[Session]:
    """Commit before the response is sent. Used with Depends(..., scope="function"): with the default
    request scope FastAPI runs this teardown *after* responding, so a client could read stale data
    right after a 200, and a failed commit would still have returned 200."""
    s = session_factory()()
    try:
        yield s
        s.commit()
    except BaseException:
        s.rollback()
        raise
    finally:
        s.close()
