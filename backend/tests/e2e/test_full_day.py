"""Full simulated day P0 → P8 through the clock service, with invariant checks (INV-04…07, INV-12)."""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

import pytest
from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session, sessionmaker

from app.config import REPO_ROOT
from app.db import models as m
from app.domain.enums import Batch, DayCloseStatus, PortionEventType, PreorderStatus
from app.services import clock_service, dayclose_service, ledger
from app.services.clock_service import ClockConfig
from app.services.refdata import RefData
from app.services.session_service import create_session
from tests.integration.helpers import prepared_ref

CFG = ClockConfig(data_dir=REPO_ROOT / "data", models_dir=REPO_ROOT / "models")
APPROVE_ALL: dict[str, Any] = {
    "p1": {"choice": "groupbuy", "alpha": 0.75},
    "p4": {"choice": "accept_recommendation"},
    "p6": {"choice": "accept_recommendation", "safety_attested": True},
}


def _tx(engine: Engine):  # type: ignore[no-untyped-def]
    factory = sessionmaker(engine, expire_on_commit=False)

    @contextmanager
    def tx() -> Iterator[Session]:
        db = factory()
        try:
            with db.begin():
                yield db
        finally:
            db.close()

    return tx


def _advance(
    engine: Engine, ref: RefData, sid: uuid.UUID, target: str, approvals: dict[str, Any]
) -> clock_service.AdvanceResult:
    with Session(engine) as db:
        s = db.get(m.DemoSession, sid)
        assert s is not None
        phase, step = s.phase, s.step
    return clock_service.advance(
        _tx(engine), sid, ref, CFG, from_phase=phase, from_step=step, target=target, approvals=approvals
    )


def _run_day(engine: Engine, ref: RefData, seed: int) -> uuid.UUID:
    with Session(engine) as db, db.begin():
        sid = create_session(db, ref, seed, None).session_id
    res = _advance(engine, ref, sid, "P8", APPROVE_ALL)
    assert res.status == "advanced", res
    return sid


def _inv06(db: Session, sid: uuid.UUID, ref: RefData, d: Any) -> None:
    for iid in ref.items:
        for batch in (Batch.LUNCH, Batch.DINNER):
            t = ledger.totals(db, sid, iid, d, batch)
            if not t.by_type:
                continue
            left = t.get(PortionEventType.COOKED) + t.get(PortionEventType.COUNT_ADJUST)
            right = (
                t.get(PortionEventType.PREORDER_PICKUP)
                + t.get(PortionEventType.WALK_IN_SALE)
                + t.get(PortionEventType.GH_PICKUP)
                + t.get(PortionEventType.DISCARD)
                + (ledger.open_preorders(db, sid, iid, d) if batch == Batch.LUNCH else 0)
                + (ledger.open_gh(db, sid, iid, d) if batch == Batch.DINNER else 0)
                + ledger.free_stock(db, sid, iid, d, batch)
            )
            assert left == right, (iid, batch, t.by_type)
            assert ledger.free_stock(db, sid, iid, d, batch) >= 0


@pytest.mark.slow
def test_full_day_invariants_and_reproducibility(sqlite_engine) -> None:  # type: ignore[no-untyped-def]
    ref = prepared_ref(sqlite_engine)
    sid = _run_day(sqlite_engine, ref, 20261210)
    with Session(sqlite_engine) as db:
        sess = db.get(m.DemoSession, sid)
        assert sess is not None and sess.phase == "P8" and not sess.advancing
        d = sess.service_date
        # INV-04: nothing of day T is still held
        held = db.scalar(
            select(func.count())
            .select_from(m.Preorder)
            .where(
                m.Preorder.session_id == sid,
                m.Preorder.service_date == d,
                m.Preorder.status == PreorderStatus.HELD.value,
            )
        )
        assert held == 0
        # INV-07: cook plans inside BR-06 bounds and approved
        for p in db.scalars(select(m.CookPlan).where(m.CookPlan.session_id == sid)):
            assert p.approved_lunch_qty is not None and p.approved_dinner_qty is not None
            assert p.locked_preorders <= p.approved_lunch_qty <= p.locked_preorders + p.lunch_cap
            assert 0 <= p.approved_dinner_qty <= p.dinner_cap
        _inv06(db, sid, ref, d)
        rows = list(db.scalars(select(m.DayClose).where(m.DayClose.session_id == sid)))
        assert len(rows) == len(ref.items)
        judge = [r for r in rows if r.merchant_id == sess.judge_merchant_id]
        assert all(r.status == DayCloseStatus.PROVISIONAL.value for r in judge)
        assert all(
            r.status == DayCloseStatus.FINAL.value for r in rows if r.merchant_id != sess.judge_merchant_id
        )
        assert all(r.walk_in_lost >= 0 and r.baseline_walk_in_lost >= 0 for r in rows)
        summary = {
            "discarded": sum(r.discarded for r in rows),
            "baseline_discarded": sum(r.baseline_discarded for r in rows),
            "walk_in_lost": sum(r.walk_in_lost for r in rows),
            "baseline_walk_in_lost": sum(r.baseline_walk_in_lost for r in rows),
            "gross_profit": sum(r.gross_profit_vnd for r in rows),
            "baseline_gross_profit": sum(r.baseline_gross_profit_vnd for r in rows),
            "gh_sold": sum(r.gh_sold for r in rows),
        }
        print("DAY SUMMARY", summary)
    # UC-M09: the judge reconciles "Đúng như sổ"
    with Session(sqlite_engine) as db, db.begin():
        sess = db.get(m.DemoSession, sid)
        assert sess is not None
        from app.domain.enums import CheckpointSource

        dayclose_service.reconcile(
            db,
            sess,
            ref,
            sess.judge_merchant_id,
            None,
            source=CheckpointSource.MERCHANT_FORM,
            now=sess.sim_now,
        )
    with Session(sqlite_engine) as db:
        sess = db.get(m.DemoSession, sid)
        assert sess is not None
        _inv06(db, sid, ref, sess.service_date)
        for iid in ref.items:
            assert ledger.free_stock(db, sid, iid, sess.service_date, Batch.DINNER) == 0
        first = sorted(
            (
                r.item_id,
                r.walk_in_sold,
                r.gh_sold,
                r.discarded,
                r.gross_profit_vnd,
                r.baseline_gross_profit_vnd,
            )
            for r in db.scalars(select(m.DayClose).where(m.DayClose.session_id == sid))
        )
    # INV-12: same seed + same actions → same results
    sid2 = _run_day(sqlite_engine, ref, 20261210)
    with Session(sqlite_engine) as db, db.begin():
        sess2 = db.get(m.DemoSession, sid2)
        assert sess2 is not None
        from app.domain.enums import CheckpointSource

        dayclose_service.reconcile(
            db,
            sess2,
            ref,
            sess2.judge_merchant_id,
            None,
            source=CheckpointSource.MERCHANT_FORM,
            now=sess2.sim_now,
        )
    with Session(sqlite_engine) as db:
        second = sorted(
            (
                r.item_id,
                r.walk_in_sold,
                r.gh_sold,
                r.discarded,
                r.gross_profit_vnd,
                r.baseline_gross_profit_vnd,
            )
            for r in db.scalars(select(m.DayClose).where(m.DayClose.session_id == sid2))
        )
    assert first == second


def test_c02_advance_stops_for_judge_decision(sqlite_engine) -> None:  # type: ignore[no-untyped-def]
    ref = prepared_ref(sqlite_engine)
    with Session(sqlite_engine) as db, db.begin():
        sid = create_session(db, ref, 3, None).session_id
    res = _advance(sqlite_engine, ref, sid, "P3", {})
    assert res.status == "stopped" and res.stopped_at == "P1"
    with Session(sqlite_engine) as db:
        sess = db.get(m.DemoSession, sid)
        assert sess is not None and sess.phase == "P1" and not sess.advancing
