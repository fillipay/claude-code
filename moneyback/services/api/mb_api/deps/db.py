from __future__ import annotations

from collections.abc import Iterator

from mb_core.db.session import session_factory
from sqlalchemy.orm import Session


def get_db() -> Iterator[Session]:
    s = session_factory()()
    try:
        yield s
        s.commit()
    except BaseException:
        s.rollback()
        raise
    finally:
        s.close()
