from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db import models as m
from app.services import ledger
from app.services.session_service import create_session, reset_session
from tests.integration.helpers import prepared_ref


def _count(db: Session, model, sid) -> int:  # type: ignore[no-untyped-def]
    return int(db.scalar(select(func.count()).select_from(model).where(model.session_id == sid)) or 0)


def test_c01_create_is_idempotent_and_isolated(sqlite_engine) -> None:  # type: ignore[no-untyped-def]
    ref = prepared_ref(sqlite_engine)
    with Session(sqlite_engine) as db, db.begin():
        a = create_session(db, ref, 1, "k1")
        a2 = create_session(db, ref, 1, "k1")
        b = create_session(db, ref, 1, "k2")
        assert a.session_id == a2.session_id != b.session_id
        assert _count(db, m.ItemSetting, a.session_id) == 40
        assert _count(db, m.Preorder, a.session_id) == len(ref.seed_preorders)
        assert _count(db, m.Preorder, b.session_id) == len(ref.seed_preorders)
        codes = list(db.scalars(select(m.PickupCode.code).where(m.PickupCode.session_id == a.session_id)))
        assert len(codes) == len(set(codes)) == len(ref.seed_preorders)


def test_c01_reset_keeps_id_and_restores_seed(sqlite_engine) -> None:  # type: ignore[no-untyped-def]
    ref = prepared_ref(sqlite_engine)
    with Session(sqlite_engine) as db, db.begin():
        s = create_session(db, ref, 7, None)
        sid = s.session_id
        reset_session(db, s, ref)
        assert s.session_id == sid and s.epoch == 1 and s.phase == "P0"
        assert _count(db, m.IngredientLot, sid) == len(ref.seed_lots)
        mv = db.scalar(
            select(func.sum(m.InventoryMovement.qty_delta)).where(m.InventoryMovement.session_id == sid)
        )
        lots = db.scalar(
            select(func.sum(m.IngredientLot.qty_remaining)).where(m.IngredientLot.session_id == sid)
        )
        assert mv == lots  # qty_remaining = Σ qty_delta


def test_inv06_lunch_free_stock_before_cooking_is_negative_by_definition(sqlite_engine) -> None:  # type: ignore[no-untyped-def]
    ref = prepared_ref(sqlite_engine)
    with Session(sqlite_engine) as db, db.begin():
        s = create_session(db, ref, 7, None)
        assert ledger.balance_ok(
            db,
            s.session_id,
            "I0101",
            s.service_date,
            __import__("app.domain.enums", fromlist=["Batch"]).Batch.LUNCH,
        )
