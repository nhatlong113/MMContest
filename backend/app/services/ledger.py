"""Portion ledger (``portion_events``) — the source of truth about portions (INV-06).

free_stock(item, batch) = cooked + Σcount_adjust − preorder_pickup − walk_in_sale − discard
                          − open_preorders (lunch only) − (gh_allocate − gh_return) (dinner only)
``no_show_return`` is informational: a no-show leaves ``open_preorders`` automatically.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import date, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db import models as m
from app.domain.enums import Batch, PortionEventType, PreorderStatus
from app.services.errors import DomainError

_SIGN = {
    PortionEventType.COOKED: 1,
    PortionEventType.COUNT_ADJUST: 1,
    PortionEventType.PREORDER_PICKUP: -1,
    PortionEventType.WALK_IN_SALE: -1,
    PortionEventType.DISCARD: -1,
    PortionEventType.GH_ALLOCATE: -1,
    PortionEventType.GH_RETURN: 1,
    PortionEventType.GH_PICKUP: 0,  # leaves the offer, not free stock
    PortionEventType.NO_SHOW_RETURN: 0,  # informational
}


@dataclass(frozen=True)
class LedgerTotals:
    by_type: dict[str, int]

    def get(self, t: PortionEventType) -> int:
        return self.by_type.get(t.value, 0)


def totals(db: Session, sid: uuid.UUID, item_id: str, d: date, batch: Batch) -> LedgerTotals:
    rows = db.execute(
        select(m.PortionEvent.type, func.coalesce(func.sum(m.PortionEvent.qty), 0))
        .where(
            m.PortionEvent.session_id == sid,
            m.PortionEvent.item_id == item_id,
            m.PortionEvent.service_date == d,
            m.PortionEvent.batch == batch.value,
        )
        .group_by(m.PortionEvent.type)
    ).all()
    return LedgerTotals({t: int(q) for t, q in rows})


def open_preorders(db: Session, sid: uuid.UUID, item_id: str, d: date) -> int:
    return int(
        db.scalar(
            select(func.coalesce(func.sum(m.Preorder.qty), 0)).where(
                m.Preorder.session_id == sid,
                m.Preorder.item_id == item_id,
                m.Preorder.service_date == d,
                m.Preorder.status == PreorderStatus.LOCKED.value,
            )
        )
        or 0
    )


def open_gh(db: Session, sid: uuid.UUID, item_id: str, d: date) -> int:
    """Portions inside golden-hour offers not yet picked up (qty_remaining + held lines)."""
    t = totals(db, sid, item_id, d, Batch.DINNER)
    return (
        t.get(PortionEventType.GH_ALLOCATE)
        - t.get(PortionEventType.GH_RETURN)
        - t.get(PortionEventType.GH_PICKUP)
    )


def free_stock(db: Session, sid: uuid.UUID, item_id: str, d: date, batch: Batch) -> int:
    t = totals(db, sid, item_id, d, batch)
    value = sum(_SIGN[PortionEventType(k)] * v for k, v in t.by_type.items())
    if batch == Batch.LUNCH:
        value -= open_preorders(db, sid, item_id, d)
    return value


def cooked(db: Session, sid: uuid.UUID, item_id: str, d: date, batch: Batch) -> int:
    return totals(db, sid, item_id, d, batch).get(PortionEventType.COOKED)


def add_event(
    db: Session,
    sid: uuid.UUID,
    *,
    merchant_id: str,
    item_id: str,
    d: date,
    etype: PortionEventType,
    batch: Batch,
    qty: int,
    sim_at: datetime,
    ref_id: str | None = None,
    check_free_stock: bool = True,
) -> None:
    """Append one ledger event. Zero quantities are never written (§8.5 portion_events)."""
    if qty == 0:
        return
    if etype != PortionEventType.COUNT_ADJUST and qty < 0:
        raise ValueError("negative quantity")
    db.add(
        m.PortionEvent(
            session_id=sid,
            merchant_id=merchant_id,
            item_id=item_id,
            service_date=d,
            type=etype.value,
            batch=batch.value,
            qty=qty,
            ref_id=ref_id,
            sim_at=sim_at,
        )
    )
    db.flush()
    decreasing = _SIGN[etype] < 0 or (etype == PortionEventType.COUNT_ADJUST and qty < 0)
    if check_free_stock and decreasing:
        fs = free_stock(db, sid, item_id, d, batch)
        if fs < 0:
            raise DomainError(
                "INTERNAL_INVARIANT",
                "free stock would become negative",
                {"item_id": item_id, "batch": batch.value, "free_stock": fs},
            )


def balance_ok(db: Session, sid: uuid.UUID, item_id: str, d: date, batch: Batch) -> bool:
    """INV-06 for one (item, batch): free_stock as defined must be >= 0 once cooked."""
    if cooked(db, sid, item_id, d, batch) == 0 and not totals(db, sid, item_id, d, batch).by_type:
        return True
    return free_stock(db, sid, item_id, d, batch) >= 0
