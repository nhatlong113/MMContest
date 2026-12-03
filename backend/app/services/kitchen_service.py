"""Cooking and food-safety expiry of the two batches (BR-16, BR-20, BR-24, UC-M05 step 3, UC-S09 1–2).

Ingredient consumption is FEFO with exact integer costing; every cook movement carries
``ref_id = "cook:<item_id>:<batch>"`` so the day close can attribute cost per item.
Items are always processed in ascending ``item_id`` (BR-24, also used by the baseline).
"""

from __future__ import annotations

import uuid
from datetime import date, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db import models as m
from app.domain.enums import Batch, MovementReason, PortionEventType
from app.services import inventory, ledger
from app.services.refdata import RefData


def cook_ref(item_id: str, batch: Batch) -> str:
    return f"cook:{item_id}:{batch.value}"


def cook(
    db: Session,
    sid: uuid.UUID,
    ref: RefData,
    *,
    item_id: str,
    batch: Batch,
    qty: int,
    d: date,
    sim_at: datetime,
) -> int:
    """Cook ``qty`` portions: FEFO ingredient consumption + ``cooked`` event. Returns the cost (VND)."""
    if qty <= 0:
        return 0
    item = ref.items[item_id]
    cost = 0
    for ing in sorted(item.bom):
        cost += inventory.take(
            db,
            sid,
            merchant_id=item.merchant_id,
            ingredient_id=ing,
            qty=item.bom[ing] * qty,
            on=d,
            reason=MovementReason.COOK_CONSUMPTION,
            sim_at=sim_at,
            ref_id=cook_ref(item_id, batch),
        )
    ledger.add_event(
        db,
        sid,
        merchant_id=item.merchant_id,
        item_id=item_id,
        d=d,
        etype=PortionEventType.COOKED,
        batch=batch,
        qty=qty,
        sim_at=sim_at,
    )
    return cost


def cook_dinner_all(db: Session, sess: m.DemoSession, ref: RefData, sim_at: datetime) -> None:
    """UC-S09 (2): cook every approved dinner batch at 16:00."""
    plans = db.scalars(
        select(m.CookPlan)
        .where(m.CookPlan.session_id == sess.session_id, m.CookPlan.service_date == sess.service_date)
        .order_by(m.CookPlan.merchant_id, m.CookPlan.item_id)
    )
    for plan in plans:
        if plan.approved_dinner_qty is None or plan.dinner_cooked_qty is not None:
            continue
        cook(
            db,
            sess.session_id,
            ref,
            item_id=plan.item_id,
            batch=Batch.DINNER,
            qty=plan.approved_dinner_qty,
            d=plan.service_date,
            sim_at=sim_at,
        )
        plan.dinner_cooked_qty = plan.approved_dinner_qty
    db.flush()


def discard_batch(db: Session, sess: m.DemoSession, ref: RefData, batch: Batch, sim_at: datetime) -> int:
    """BR-20: discard the remaining free stock of a batch whose hold time ended. Returns portions."""
    total = 0
    for iid in sorted(ref.items):
        it = ref.items[iid]
        left = ledger.free_stock(db, sess.session_id, iid, sess.service_date, batch)
        if left > 0:
            ledger.add_event(
                db,
                sess.session_id,
                merchant_id=it.merchant_id,
                item_id=iid,
                d=sess.service_date,
                etype=PortionEventType.DISCARD,
                batch=batch,
                qty=left,
                sim_at=sim_at,
            )
            total += left
    db.flush()
    return total


def cook_cost_by_item(db: Session, sid: uuid.UUID) -> dict[str, int]:
    """Σ cost_vnd of cook movements per item (day_close.ingredient_cost_vnd)."""
    rows = db.execute(
        select(m.InventoryMovement.ref_id, func.sum(m.InventoryMovement.cost_vnd))
        .where(
            m.InventoryMovement.session_id == sid,
            m.InventoryMovement.reason == MovementReason.COOK_CONSUMPTION.value,
        )
        .group_by(m.InventoryMovement.ref_id)
    ).all()
    out: dict[str, int] = {}
    for ref_id, cost in rows:
        item_id = str(ref_id).split(":")[1]
        out[item_id] = out.get(item_id, 0) + int(cost)
    return out
