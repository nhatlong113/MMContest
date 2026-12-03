"""Ingredient lots with FEFO consumption and exact integer costing (BR-16, BR-23).

FEFO key: (expiry_date, received_date, seq). Each outgoing movement costs
⌊|qty| × total_cost / qty_initial⌋; the movement that empties a lot takes the remainder so the
sum of outgoing costs equals ``total_cost_vnd`` exactly.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db import models as m
from app.domain.enums import LotSource, MovementReason
from app.services.errors import DomainError


def next_seq(db: Session, sid: uuid.UUID) -> int:
    cur = db.scalar(select(func.max(m.IngredientLot.seq)).where(m.IngredientLot.session_id == sid))
    return int(cur or 0) + 1


def add_lot(
    db: Session,
    sid: uuid.UUID,
    *,
    merchant_id: str,
    ingredient_id: str,
    qty: int,
    total_cost_vnd: int,
    received: date,
    shelf_life_days: int,
    source: LotSource,
    reason: MovementReason,
    sim_at: datetime,
    allocation_id: uuid.UUID | None = None,
    ref_id: str | None = None,
    expiry: date | None = None,
) -> m.IngredientLot:
    if qty <= 0 or total_cost_vnd < 0:
        raise ValueError("lot quantity must be > 0 and cost >= 0")
    lot = m.IngredientLot(
        session_id=sid,
        merchant_id=merchant_id,
        ingredient_id=ingredient_id,
        qty_initial=qty,
        qty_remaining=qty,
        total_cost_vnd=total_cost_vnd,
        received_date=received,
        expiry_date=expiry or received + timedelta(days=shelf_life_days - 1),
        seq=next_seq(db, sid),
        source=source.value,
        allocation_id=allocation_id,
    )
    db.add(lot)
    db.flush()
    db.add(
        m.InventoryMovement(
            session_id=sid,
            lot_id=lot.lot_id,
            qty_delta=qty,
            reason=reason.value,
            cost_vnd=total_cost_vnd,
            ref_id=ref_id,
            sim_at=sim_at,
        )
    )
    return lot


def usable_lots(
    db: Session, sid: uuid.UUID, merchant_id: str, ingredient_id: str, on: date
) -> list[m.IngredientLot]:
    return list(
        db.scalars(
            select(m.IngredientLot)
            .where(
                m.IngredientLot.session_id == sid,
                m.IngredientLot.merchant_id == merchant_id,
                m.IngredientLot.ingredient_id == ingredient_id,
                m.IngredientLot.qty_remaining > 0,
                m.IngredientLot.expiry_date >= on,
            )
            .order_by(m.IngredientLot.expiry_date, m.IngredientLot.received_date, m.IngredientLot.seq)
        )
    )


def inventory_on(db: Session, sid: uuid.UUID, merchant_id: str, on: date) -> dict[str, int]:
    rows = db.execute(
        select(m.IngredientLot.ingredient_id, func.sum(m.IngredientLot.qty_remaining))
        .where(
            m.IngredientLot.session_id == sid,
            m.IngredientLot.merchant_id == merchant_id,
            m.IngredientLot.qty_remaining > 0,
            m.IngredientLot.expiry_date >= on,
        )
        .group_by(m.IngredientLot.ingredient_id)
    ).all()
    return {i: int(q) for i, q in rows}


def _outgoing_cost(db: Session, lot: m.IngredientLot, qty: int) -> int:
    """Cost of taking ``qty`` out of ``lot`` (remainder rule when it empties the lot)."""
    if qty == lot.qty_remaining:
        spent = db.scalar(
            select(func.coalesce(func.sum(m.InventoryMovement.cost_vnd), 0)).where(
                m.InventoryMovement.lot_id == lot.lot_id, m.InventoryMovement.qty_delta < 0
            )
        )
        return int(lot.total_cost_vnd - int(spent or 0))
    return (qty * lot.total_cost_vnd) // lot.qty_initial


def take(
    db: Session,
    sid: uuid.UUID,
    *,
    merchant_id: str,
    ingredient_id: str,
    qty: int,
    on: date,
    reason: MovementReason,
    sim_at: datetime,
    ref_id: str | None = None,
) -> int:
    """FEFO consumption; returns the exact cost. Raises INGREDIENT_INSUFFICIENT."""
    if qty <= 0:
        return 0
    lots = usable_lots(db, sid, merchant_id, ingredient_id, on)
    if sum(lt.qty_remaining for lt in lots) < qty:
        raise DomainError(
            "INGREDIENT_INSUFFICIENT",
            "Không đủ nguyên liệu",
            {"ingredient_id": ingredient_id, "need": qty, "have": sum(lt.qty_remaining for lt in lots)},
        )
    left = qty
    cost = 0
    for lot in lots:
        if left == 0:
            break
        part = min(left, lot.qty_remaining)
        c = _outgoing_cost(db, lot, part)
        lot.qty_remaining -= part
        db.add(
            m.InventoryMovement(
                session_id=sid,
                lot_id=lot.lot_id,
                qty_delta=-part,
                reason=reason.value,
                cost_vnd=c,
                ref_id=ref_id,
                sim_at=sim_at,
            )
        )
        cost += c
        left -= part
    db.flush()
    return cost


def cheapest_unit_price(offers_for_ingredient: list[tuple[int, int]]) -> tuple[int, int]:
    """Pick (price_per_pack, pack_size) with the lowest price per base unit (tier 1)."""
    return min(offers_for_ingredient, key=lambda pp: (pp[0] / pp[1], pp[1]))


def adjust_to(
    db: Session,
    sid: uuid.UUID,
    *,
    merchant_id: str,
    ingredient_id: str,
    target_qty: int,
    on: date,
    shelf_life_days: int,
    unit_price: tuple[int, int],
    sim_at: datetime,
) -> int:
    """UC-M01: set usable stock to an absolute value (decrease FEFO, increase = new lot)."""
    if target_qty < 0:
        raise DomainError("VALIDATION_ERROR", "Số lượng không được âm")
    current = sum(lt.qty_remaining for lt in usable_lots(db, sid, merchant_id, ingredient_id, on))
    delta = target_qty - current
    if delta < 0:
        take(
            db,
            sid,
            merchant_id=merchant_id,
            ingredient_id=ingredient_id,
            qty=-delta,
            on=on,
            reason=MovementReason.MANUAL_ADJUST,
            sim_at=sim_at,
        )
    elif delta > 0:
        price, pack = unit_price
        add_lot(
            db,
            sid,
            merchant_id=merchant_id,
            ingredient_id=ingredient_id,
            qty=delta,
            total_cost_vnd=(delta * price) // pack,
            received=on,
            shelf_life_days=shelf_life_days,
            source=LotSource.MANUAL_ADJUST,
            reason=MovementReason.MANUAL_ADJUST,
            sim_at=sim_at,
        )
    return delta


def expire_before(db: Session, sid: uuid.UUID, on: date, sim_at: datetime) -> int:
    """Write off every lot with expiry < on (S03). Returns written-off cost (VND)."""
    lots = list(
        db.scalars(
            select(m.IngredientLot).where(
                m.IngredientLot.session_id == sid,
                m.IngredientLot.qty_remaining > 0,
                m.IngredientLot.expiry_date < on,
            )
        )
    )
    total = 0
    for lot in lots:
        c = _outgoing_cost(db, lot, lot.qty_remaining)
        db.add(
            m.InventoryMovement(
                session_id=sid,
                lot_id=lot.lot_id,
                qty_delta=-lot.qty_remaining,
                reason=MovementReason.EXPIRED.value,
                cost_vnd=c,
                sim_at=sim_at,
            )
        )
        lot.qty_remaining = 0
        total += c
    db.flush()
    return total


def weighted_unit_cost(
    db: Session, sid: uuid.UUID, merchant_id: str, ingredient_id: str, on: date
) -> float | None:
    lots = usable_lots(db, sid, merchant_id, ingredient_id, on)
    qty = sum(lt.qty_remaining for lt in lots)
    if qty == 0:
        return None
    return sum(lt.qty_remaining * lt.total_cost_vnd / lt.qty_initial for lt in lots) / qty
