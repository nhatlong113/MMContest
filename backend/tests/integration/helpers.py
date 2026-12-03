from __future__ import annotations

from sqlalchemy import Engine
from sqlalchemy.orm import Session

from app.config import REPO_ROOT
from app.seed.loader import load_reference
from app.services.refdata import RefData, load_refdata

DATA = REPO_ROOT / "data"


def prepared_ref(engine: Engine) -> RefData:
    load_reference(engine, DATA)
    with Session(engine) as db:
        return load_refdata(db, DATA)
