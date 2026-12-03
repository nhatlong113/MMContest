from __future__ import annotations

import os

import pytest
from sqlalchemy import Engine

from app.db.base import Base
from app.db.engine import make_engine

PG_URL = os.environ.get("TEST_PG_URL", "postgresql+psycopg://sm:sm@localhost:5432/smtest")


@pytest.fixture()
def sqlite_engine(tmp_path) -> Engine:  # type: ignore[no-untyped-def]
    engine = make_engine(f"sqlite:///{tmp_path / 'test.db'}")
    Base.metadata.create_all(engine)
    yield engine
    engine.dispose()


@pytest.fixture()
def pg_engine() -> Engine:  # type: ignore[no-untyped-def]
    engine = make_engine(PG_URL)
    try:
        with engine.connect():
            pass
    except Exception:  # pragma: no cover
        pytest.skip("PostgreSQL not available")
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    yield engine
    Base.metadata.drop_all(engine)
    engine.dispose()
