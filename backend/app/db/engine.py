"""Engine/session factory and the per-session write lock (SYSTEM_DESIGN §9 intro).

Every write transaction locks the ``demo_sessions`` row exclusively so that writes of one
session are serialized (BR-07/BR-09/free_stock checks can never be passed twice at once).
PostgreSQL: SELECT … FOR UPDATE.  SQLite: BEGIN IMMEDIATE (database-level write lock).
"""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from functools import lru_cache

from sqlalchemy import Engine, create_engine, event, select
from sqlalchemy.orm import Session, sessionmaker

from app.config import get_settings
from app.db.models import DemoSession


def _is_sqlite(url: str) -> bool:
    return url.startswith("sqlite")


def make_engine(url: str) -> Engine:
    if _is_sqlite(url):
        engine = create_engine(url, connect_args={"check_same_thread": False, "timeout": 30})

        @event.listens_for(engine, "connect")
        def _sqlite_pragmas(dbapi_conn, _rec):  # type: ignore[no-untyped-def]
            dbapi_conn.isolation_level = None  # we emit BEGIN ourselves
            cur = dbapi_conn.cursor()
            cur.execute("PRAGMA foreign_keys=ON")
            cur.execute("PRAGMA journal_mode=WAL")
            cur.close()

        @event.listens_for(engine, "begin")
        def _sqlite_begin(conn):  # type: ignore[no-untyped-def]
            conn.exec_driver_sql("BEGIN IMMEDIATE")

        return engine
    return create_engine(url, pool_pre_ping=True, pool_size=5, max_overflow=5)


@lru_cache(maxsize=1)
def get_engine() -> Engine:
    return make_engine(get_settings().database_url)


def make_sessionmaker(engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(bind=engine, expire_on_commit=False, autoflush=True)


@contextmanager
def session_scope(factory: sessionmaker[Session]) -> Iterator[Session]:
    db = factory()
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def lock_session_row(db: Session, session_id: uuid.UUID) -> DemoSession | None:
    """Exclusive lock on the demo session row for the rest of the transaction."""
    stmt = select(DemoSession).where(DemoSession.session_id == session_id)
    bind = db.get_bind()
    if not _is_sqlite(str(bind.engine.url)):
        stmt = stmt.with_for_update()
    return db.execute(stmt).scalar_one_or_none()
