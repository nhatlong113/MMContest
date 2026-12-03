"""B · pre-orders: capacity (BR-07), locking (BR-08), same-day acceptance (BR-09), duplicate
day (BR-26), price re-check (BR-18), no-show (BR-10), pickups (UC-M06/B06)."""

from __future__ import annotations

import uuid
from datetime import date, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db import models as m
from app.domain.core import PICKUP_END, PICKUP_START, at, lock_time_for
from app.domain.enums import (
    Batch,
    PaymentStatus,
    PickedUpBy,
    PickupOwner,
    PortionEventType,
    PreorderSource,
    PreorderStatus,
)
from app.services import inventory, ledger
from app.services.errors import DomainError
from app.services.refdata import RefData
from app.services.session_service import new_pickup_code

COUNTED = (
    PreorderStatus.HELD.value,
    PreorderStatus.LOCKED.value,
    PreorderStatus.PICKED_UP.value,
    PreorderStatus.NO_SHOW.value,
)


def capacity_used(db: Session, sid: uuid.UUID, item_id: str, d: date) -> int:
    return int(
        db.scalar(
            select(func.coalesce(func.sum(m.Preorder.qty), 0)).where(
                m.Preorder.session_id == sid,
                m.Preorder.item_id == item_id,
                m.Preorder.service_date == d,
                m.Preorder.status.in_(COUNTED),
            )
        )
        or 0
    )


def locked_by_item(db: Session, sid: uuid.UUID, merchant_id: str, d: date) -> dict[str, int]:
    rows = db.execute(
        select(m.Preorder.item_id, func.sum(m.Preorder.qty))
        .where(
            m.Preorder.session_id == sid,
            m.Preorder.merchant_id == merchant_id,
            m.Preorder.service_date == d,
            m.Preorder.status.in_(
                (PreorderStatus.LOCKED.value, PreorderStatus.PICKED_UP.value, PreorderStatus.NO_SHOW.value)
            ),
        )
        .group_by(m.Preorder.item_id)
    ).all()
    return {i: int(q) for i, q in rows}


def buyer_has_day(db: Session, sid: uuid.UUID, buyer_id: str, d: date) -> bool:
    """BR-26: one active lunch per buyer per service date."""
    return bool(
        db.scalar(
            select(func.count())
            .select_from(m.Preorder)
            .where(
                m.Preorder.session_id == sid,
                m.Preorder.buyer_id == buyer_id,
                m.Preorder.service_date == d,
                m.Preorder.status != PreorderStatus.CANCELLED.value,
            )
        )
    )


def undelivered_for(db: Session, sid: uuid.UUID, merchant_id: str, d: date) -> dict[str, int]:
    """Ordered-but-undelivered ingredient quantities for service date d (BR-09 Avail)."""
    rows = db.execute(
        select(m.GroupbuyPurchaseLine.ingredient_id, func.sum(m.GroupbuyAllocation.qty_base))
        .join(m.GroupbuyPurchaseLine, m.GroupbuyPurchaseLine.line_id == m.GroupbuyAllocation.line_id)
        .join(m.GroupbuyCycle, m.GroupbuyCycle.cycle_id == m.GroupbuyPurchaseLine.cycle_id)
        .where(
            m.GroupbuyAllocation.session_id == sid,
            m.GroupbuyAllocation.merchant_id == merchant_id,
            m.GroupbuyAllocation.delivered.is_(False),
            m.GroupbuyCycle.service_date == d,
        )
        .group_by(m.GroupbuyPurchaseLine.ingredient_id)
    ).all()
    return {i: int(q) for i, q in rows}


def br09_violations(
    db: Session, sid: uuid.UUID, ref: RefData, merchant_id: str, d: date, extra: dict[str, int]
) -> list[str]:
    """BR-09: Σᵢ BOMᵢⱼ·Lᵢ ≤ Avail_j(T) ∀j and ΣLᵢ ≤ capacity, after adding ``extra``."""
    locked = locked_by_item(db, sid, merchant_id, d)
    for k, v in extra.items():
        locked[k] = locked.get(k, 0) + v
    avail = inventory.inventory_on(db, sid, merchant_id, d)
    for k, v in undelivered_for(db, sid, merchant_id, d).items():
        avail[k] = avail.get(k, 0) + v
    need: dict[str, int] = {}
    for iid, qty in locked.items():
        for ing, per in ref.items[iid].bom.items():
            need[ing] = need.get(ing, 0) + per * qty
    out = [
        f"BR-09: thiếu {ing} ({q} > {avail.get(ing, 0)})"
        for ing, q in sorted(need.items())
        if q > avail.get(ing, 0)
    ]
    if sum(locked.values()) > ref.merchants[merchant_id].daily_cook_capacity:
        out.append("BR-09: vượt sức nấu tối đa/ngày")
    return out


def lock_due(db: Session, sess: m.DemoSession, now: datetime) -> int:
    """UC-S01: lock every held pre-order whose lock time has passed."""
    n = 0
    for p in db.scalars(
        select(m.Preorder).where(
            m.Preorder.session_id == sess.session_id, m.Preorder.status == PreorderStatus.HELD.value
        )
    ):
        if lock_time_for(p.service_date) <= now:
            p.status = PreorderStatus.LOCKED.value
            p.sim_locked_at = now
            n += 1
    db.flush()
    return n


def create_preorder(
    db: Session,
    sess: m.DemoSession,
    ref: RefData,
    *,
    buyer_id: str,
    item_id: str,
    service_date: date,
    expected_unit_price_vnd: int | None,
    source: PreorderSource,
    idempotency_key: str,
    now: datetime,
    plan_id: uuid.UUID | None = None,
    check_br09: bool,
) -> m.Preorder:
    """Shared creation path for meal-plan days and same-day orders (all checks inside)."""
    sid = sess.session_id
    if item_id not in ref.items:
        raise DomainError("NOT_FOUND", "Món không tồn tại")
    setting = db.get(m.ItemSetting, (sid, item_id))
    assert setting is not None
    if expected_unit_price_vnd is not None and expected_unit_price_vnd != setting.preorder_price_vnd:
        raise DomainError(
            "PRICE_CHANGED",
            "Giá đã thay đổi, vui lòng xác nhận lại",
            {"item_id": item_id, "price_vnd": setting.preorder_price_vnd},
        )
    if buyer_has_day(db, sid, buyer_id, service_date):
        raise DomainError("DUPLICATE_DAY", "Bạn đã có suất cho ngày này", {"date": service_date.isoformat()})
    if capacity_used(db, sid, item_id, service_date) + 1 > setting.preorder_capacity:
        raise DomainError("CAPACITY_EXCEEDED", "Món đã hết suất đặt trước cho ngày này", {"item_id": item_id})
    merchant_id = ref.items[item_id].merchant_id
    if check_br09:
        bad = br09_violations(db, sid, ref, merchant_id, service_date, {item_id: 1})
        if bad:
            code = "CAPACITY_EXCEEDED" if all("sức nấu" in b for b in bad) else "INGREDIENT_INSUFFICIENT"
            raise DomainError(
                code, "Quán đã đủ nguyên liệu/sức nấu cho số suất hiện tại", {"violations": bad}
            )
    status = PreorderStatus.LOCKED if source == PreorderSource.SAME_DAY else PreorderStatus.HELD
    pid = uuid.uuid4()
    code = new_pickup_code(db, sess, PickupOwner.PREORDER, pid)
    p = m.Preorder(
        preorder_id=pid,
        session_id=sid,
        buyer_id=buyer_id,
        merchant_id=merchant_id,
        item_id=item_id,
        plan_id=plan_id,
        service_date=service_date,
        qty=1,
        unit_price_vnd=setting.preorder_price_vnd,
        list_price_vnd=setting.list_price_vnd,
        source=source.value,
        status=status.value,
        pickup_code=code,
        idempotency_key=idempotency_key,
        payment_status=PaymentStatus.SIMULATED_PAID.value,
        sim_created_at=now,
        sim_locked_at=now if status == PreorderStatus.LOCKED else None,
    )
    db.add(p)
    db.flush()
    return p


def cancel_preorder(db: Session, sess: m.DemoSession, p: m.Preorder, now: datetime) -> None:
    if p.status != PreorderStatus.HELD.value or now >= lock_time_for(p.service_date):
        raise DomainError("LOCKED", "Suất đã khóa, không sửa/hủy được")
    p.status = PreorderStatus.CANCELLED.value
    p.sim_closed_at = now
    db.flush()


def process_no_shows(db: Session, sess: m.DemoSession, d: date, at_time: datetime) -> int:
    """UC-S04 at 13:30: locked & not picked → no_show; portion returns to lunch free stock."""
    n = 0
    for p in db.scalars(
        select(m.Preorder).where(
            m.Preorder.session_id == sess.session_id,
            m.Preorder.service_date == d,
            m.Preorder.status == PreorderStatus.LOCKED.value,
        )
    ):
        p.status = PreorderStatus.NO_SHOW.value
        p.sim_closed_at = at_time
        ledger.add_event(
            db,
            sess.session_id,
            merchant_id=p.merchant_id,
            item_id=p.item_id,
            d=d,
            etype=PortionEventType.NO_SHOW_RETURN,
            batch=Batch.LUNCH,
            qty=p.qty,
            sim_at=at_time,
            ref_id=str(p.preorder_id),
        )
        n += 1
    db.flush()
    return n


def pick_up_preorder(db: Session, sess: m.DemoSession, p: m.Preorder, now: datetime, by: PickedUpBy) -> None:
    if p.status != PreorderStatus.LOCKED.value:
        raise DomainError("LOCKED", "Suất không ở trạng thái chờ lấy")
    if not (at(p.service_date, PICKUP_START) <= now < at(p.service_date, PICKUP_END)):
        raise DomainError("OUTSIDE_PICKUP_WINDOW", "Ngoài khung giờ lấy suất (11:00–13:30)")
    ledger.add_event(
        db,
        sess.session_id,
        merchant_id=p.merchant_id,
        item_id=p.item_id,
        d=p.service_date,
        etype=PortionEventType.PREORDER_PICKUP,
        batch=Batch.LUNCH,
        qty=p.qty,
        sim_at=now,
        ref_id=str(p.preorder_id),
        check_free_stock=False,  # pickups consume reserved (open) portions, not free stock
    )
    p.status = PreorderStatus.PICKED_UP.value
    p.picked_up_by = by.value
    p.sim_closed_at = now
    db.flush()
