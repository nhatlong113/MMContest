from __future__ import annotations

import pytest
from sqlalchemy import inspect

from app.db.base import Base


def _check(engine) -> None:  # type: ignore[no-untyped-def]
    names = set(inspect(engine).get_table_names())
    assert set(Base.metadata.tables) <= names


def test_schema_sqlite(sqlite_engine) -> None:  # type: ignore[no-untyped-def]
    _check(sqlite_engine)


@pytest.mark.postgres
def test_schema_postgres(pg_engine) -> None:  # type: ignore[no-untyped-def]
    _check(pg_engine)
