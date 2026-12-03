"""A · golden hour: publish/decline/cancel offers (UC-M08), reservation groups (UC-B05, BR-11,
BR-22, BR-28), pickups, expiry (UC-S05) and closing (UC-S06 step 1–2)."""

from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db import models as m
from app.domain.core import GH_START, HOLD_MINUTES, MAX_ACTIVE_HOLDS, at, gh_window_end, price_levels
from app.domain.enums import (
    Batch,
    OfferStatus,
    PaymentStatus,
    PickedUpBy,
    PickupOwner,
    PortionEventType,
    PriceLevel,
    RecDecision,
    ReservationStatus,
)
from app.services import ledger
from app.services.errors import DomainError
from app.services.refdata import RefData
from app.services.session_service import new_pickup_code


def latest_rec(db: Session, sid: uuid.UUID, item_id: str, d: date) -> m.GoldenHourRecommendation | None:
    return db.scalar(
        select(m.GoldenHourRecommendation)
        .where(
            m.GoldenHourRecommendation.session_id == sid,
            m.GoldenHourRecommendation.item_id == item_id,
            m.GoldenHourRecommendation.service_date == d,
        )
        .order_by(m.GoldenHourRecommendation.seq.desc())
        .limit(1)
    )


def active_offer(db: Session, sid: uuid.UUID, item_id: str, d: date) -> m.GoldenHourOffer | None:
    return db.scalar(
        select(m.GoldenHourOffer).where(
            m.GoldenHourOffer.session_id == sid,
            m.GoldenHourOffer.item_id == item_id,
            m.GoldenHourOffer.service_date == d,
            m.GoldenHourOffer.status.in_((OfferStatus.PUBLISHED.value, OfferStatus.SOLD_OUT.value)),
        )
    )


def dinner_planned(db: Session, sid: uuid.UUID, merchant_id: str, item_id: str, d: date) -> int:
    plan = db.get(m.CookPlan, (sid, merchant_id, item_id, d))
    return 0 if plan is None or plan.approved_dinner_qty is None else plan.approved_dinner_qty


def gh_capacity(db: Session, sid: uuid.UUID, merchant_id: str, item_id: str, d: date) -> int:
    """BR-27: portions that may enter golden hour = min(dinner free stock, approved c_D) minus
    portions already allocated to golden hour."""
    free = ledger.free_stock(db, sid, item_id, d, Batch.DINNER)
    allocated = ledger.open_gh(db, sid, item_id, d)
    sold = ledger.totals(db, sid, item_id, d, Batch.DINNER).get(PortionEventType.GH_PICKUP)
    planned_room = dinner_planned(db, sid, merchant_id, item_id, d) - allocated - sold
    return max(0, min(free, planned_room))


def publish(
    db: Session,
    sess: m.DemoSession,
    ref: RefData,
    *,
    rec_id: uuid.UUID,
    qty_total: int,
    price_vnd: int,
    safety_attested: bool,
    published_by: PickedUpBy,
    now: datetime,
) -> m.GoldenHourOffer:
    sid = sess.session_id
    rec = db.get(m.GoldenHourRecommendation, rec_id)
    if rec is None or rec.session_id != sid:
        raise DomainError("NOT_FOUND", "Không tìm thấy đề xuất")
    item = ref.items[rec.item_id]
    if published_by == PickedUpBy.MERCHANT and item.merchant_id != sess.judge_merchant_id:
        raise DomainError("NOT_FOUND", "Không tìm thấy đề xuất")
    latest = latest_rec(db, sid, rec.item_id, rec.service_date)
    if latest is None or latest.rec_id != rec.rec_id or rec.decision != RecDecision.PENDING.value:
        raise DomainError("STALE_RECOMMENDATION", "Đề xuất đã cũ, vui lòng xem đề xuất mới nhất")
    if active_offer(db, sid, rec.item_id, rec.service_date) is not None:
        raise DomainError("LOCKED", "Món đã có ưu đãi đang hoạt động")
    setting = db.get(m.ItemSetting, (sid, rec.item_id))
    assert setting is not None
    levels = dict((p, lv) for lv, p in price_levels(setting.list_price_vnd, setting.floor_price_vnd))
    violations: list[str] = []
    code = None
    if price_vnd not in levels:
        violations.append("BR-02: giá không thuộc các mức cho phép")
        code = code or "INVALID_PRICE_LEVEL"
    cap = gh_capacity(db, sid, item.merchant_id, rec.item_id, rec.service_date)
    if qty_total < 1 or qty_total > cap:
        violations.append(f"BR-04/BR-27: số suất phải từ 1 đến {cap}")
        code = code or "QTY_EXCEEDS_STOCK"
    if not safety_attested:
        violations.append("BR-19: chưa xác nhận an toàn thực phẩm")
        code = code or "SAFETY_NOT_ATTESTED"
    if code:
        raise DomainError(code, "Không đăng được giờ vàng", {"violations": violations})
    hold = ref.hold_hours[item.category]
    offer = m.GoldenHourOffer(
        session_id=sid,
        rec_id=rec.rec_id,
        merchant_id=item.merchant_id,
        item_id=rec.item_id,
        service_date=rec.service_date,
        qty_total=qty_total,
        qty_remaining=qty_total,
        price_vnd=price_vnd,
        price_level=levels[price_vnd].value,
        list_price_vnd=setting.list_price_vnd,
        window_start=at(rec.service_date, GH_START),
        window_end=gh_window_end(rec.service_date, hold),
        safety_attested=True,
        published_by=published_by.value,
        status=OfferStatus.PUBLISHED.value,
    )
    db.add(offer)
    db.flush()
    ledger.add_event(
        db,
        sid,
        merchant_id=item.merchant_id,
        item_id=rec.item_id,
        d=rec.service_date,
        etype=PortionEventType.GH_ALLOCATE,
        batch=Batch.DINNER,
        qty=qty_total,
        sim_at=now,
        ref_id=str(offer.offer_id),
    )
    rec.decision = RecDecision.PUBLISHED.value
    db.flush()
    return offer


def decline(db: Session, sess: m.DemoSession, rec_id: uuid.UUID) -> None:
    rec = db.get(m.GoldenHourRecommendation, rec_id)
    if rec is None or rec.session_id != sess.session_id:
        raise DomainError("NOT_FOUND", "Không tìm thấy đề xuất")
    latest = latest_rec(db, sess.session_id, rec.item_id, rec.service_date)
    if latest is None or latest.rec_id != rec.rec_id or rec.decision != RecDecision.PENDING.value:
        raise DomainError("STALE_RECOMMENDATION", "Đề xuất đã cũ")
    rec.decision = RecDecision.DECLINED.value
    db.flush()


def cancel_offer(db: Session, sess: m.DemoSession, offer: m.GoldenHourOffer, now: datetime) -> None:
    """Merchant cancel (only in P6 — enforced by the phase matrix). Returns portions."""
    if offer.status not in (OfferStatus.PUBLISHED.value, OfferStatus.SOLD_OUT.value):
        raise DomainError("LOCKED", "Ưu đãi đã đóng hoặc đã hủy")
    ledger.add_event(
        db,
        sess.session_id,
        merchant_id=offer.merchant_id,
        item_id=offer.item_id,
        d=offer.service_date,
        etype=PortionEventType.GH_RETURN,
        batch=Batch.DINNER,
        qty=offer.qty_remaining,
        sim_at=now,
        ref_id=str(offer.offer_id),
    )
    offer.qty_remaining = 0
    offer.status = OfferStatus.CANCELLED.value
    rec = db.get(m.GoldenHourRecommendation, offer.rec_id)
    if rec is not None:
        rec.decision = RecDecision.SUPERSEDED.value
    db.flush()


def visible_offers(db: Session, sid: uuid.UUID, now: datetime) -> list[m.GoldenHourOffer]:
    return list(
        db.scalars(
            select(m.GoldenHourOffer).where(
                m.GoldenHourOffer.session_id == sid,
                m.GoldenHourOffer.status == OfferStatus.PUBLISHED.value,
                m.GoldenHourOffer.window_start <= now,
                m.GoldenHourOffer.window_end > now,
                m.GoldenHourOffer.qty_remaining > 0,
            )
        )
    )


def _held_count(db: Session, sid: uuid.UUID, buyer_id: str) -> int:
    return int(
        db.scalar(
            select(func.count())
            .select_from(m.ReservationGroup)
            .where(
                m.ReservationGroup.session_id == sid,
                m.ReservationGroup.buyer_id == buyer_id,
                m.ReservationGroup.status == ReservationStatus.HELD.value,
            )
        )
        or 0
    )


def reserve(
    db: Session,
    sess: m.DemoSession,
    *,
    buyer_id: str,
    lines: list[tuple[uuid.UUID, int, int | None]],  # (offer_id, qty, expected_unit_price)
    idempotency_key: str,
    now: datetime,
    is_channel_switch: bool = False,
    enforce_hold_limit: bool = True,
) -> m.ReservationGroup:
    """All-or-nothing reservation group (BR-22) — one transaction, one pickup code."""
    sid = sess.session_id
    if not lines:
        raise DomainError("VALIDATION_ERROR", "Combo trống")
    ids = [o for o, _, _ in lines]
    if len(set(ids)) != len(ids) or any(q < 1 for _, q, _ in lines):
        raise DomainError("VALIDATION_ERROR", "Dòng đặt giữ không hợp lệ")
    offers = {
        o.offer_id: o
        for o in db.scalars(select(m.GoldenHourOffer).where(m.GoldenHourOffer.offer_id.in_(ids)))
    }
    if len(offers) != len(ids) or any(o.session_id != sid for o in offers.values()):
        raise DomainError("NOT_FOUND", "Không tìm thấy ưu đãi")
    if len({o.merchant_id for o in offers.values()}) != 1:
        raise DomainError("VALIDATION_ERROR", "Mọi dòng phải cùng một quán")
    if enforce_hold_limit and _held_count(db, sid, buyer_id) >= MAX_ACTIVE_HOLDS:
        raise DomainError("HOLD_LIMIT", "Bạn đã có 2 nhóm đặt giữ đang hiệu lực")
    for oid, qty, expected in lines:
        o = offers[oid]
        if o.status not in (OfferStatus.PUBLISHED.value, OfferStatus.SOLD_OUT.value) or not (
            o.window_start <= now < o.window_end
        ):
            raise DomainError("OFFER_CLOSED", "Ưu đãi không còn mở", {"offer_id": str(oid)})
        if expected is not None and expected != o.price_vnd:
            raise DomainError(
                "PRICE_CHANGED", "Giá đã thay đổi", {"offer_id": str(oid), "price_vnd": o.price_vnd}
            )
        if o.qty_remaining < qty:
            raise DomainError(
                "OUT_OF_STOCK", "Không đủ suất", {"offer_id": str(oid), "remaining": o.qty_remaining}
            )
    gid = uuid.uuid4()
    code = new_pickup_code(db, sess, PickupOwner.RESERVATION_GROUP, gid)
    total = 0
    merchant_id = next(iter(offers.values())).merchant_id
    expires = min([now + timedelta(minutes=HOLD_MINUTES)] + [offers[o].window_end for o in ids])
    group = m.ReservationGroup(
        group_id=gid,
        session_id=sid,
        buyer_id=buyer_id,
        merchant_id=merchant_id,
        status=ReservationStatus.HELD.value,
        hold_expires_at=expires,
        total_vnd=0,
        payment_status=PaymentStatus.SIMULATED_PAID.value,
        is_channel_switch=is_channel_switch,
        pickup_code=code,
        idempotency_key=idempotency_key,
        sim_created_at=now,
    )
    db.add(group)
    db.flush()
    for oid, qty, _ in lines:
        o = offers[oid]
        o.qty_remaining -= qty
        if o.qty_remaining == 0:
            o.status = OfferStatus.SOLD_OUT.value
        db.add(
            m.ReservationLine(session_id=sid, group_id=gid, offer_id=oid, qty=qty, unit_price_vnd=o.price_vnd)
        )
        total += qty * o.price_vnd
    group.total_vnd = total
    db.flush()
    return group


def _return_lines(db: Session, group: m.ReservationGroup) -> None:
    for line in db.scalars(select(m.ReservationLine).where(m.ReservationLine.group_id == group.group_id)):
        o = db.get(m.GoldenHourOffer, line.offer_id)
        assert o is not None
        o.qty_remaining += line.qty
        if o.status == OfferStatus.SOLD_OUT.value and o.qty_remaining > 0:
            o.status = OfferStatus.PUBLISHED.value


def cancel_group(db: Session, group: m.ReservationGroup) -> None:
    if group.status != ReservationStatus.HELD.value:
        raise DomainError("LOCKED", "Nhóm đặt giữ không còn hiệu lực")
    _return_lines(db, group)
    group.status = ReservationStatus.CANCELLED.value
    group.payment_status = PaymentStatus.SIMULATED_REFUNDED.value
    db.flush()


def expire_holds(db: Session, sid: uuid.UUID, now: datetime) -> int:
    n = 0
    for g in db.scalars(
        select(m.ReservationGroup).where(
            m.ReservationGroup.session_id == sid,
            m.ReservationGroup.status == ReservationStatus.HELD.value,
            m.ReservationGroup.hold_expires_at <= now,
        )
    ):
        _return_lines(db, g)
        g.status = ReservationStatus.EXPIRED.value
        g.payment_status = PaymentStatus.SIMULATED_REFUNDED.value
        n += 1
    db.flush()
    return n


def pick_up_group(
    db: Session, sess: m.DemoSession, group: m.ReservationGroup, now: datetime, by: PickedUpBy
) -> None:
    if group.status != ReservationStatus.HELD.value:
        raise DomainError(
            "HOLD_EXPIRED" if group.status == ReservationStatus.EXPIRED.value else "LOCKED",
            "Nhóm đặt giữ không còn hiệu lực",
        )
    if now >= group.hold_expires_at:
        raise DomainError("HOLD_EXPIRED", "Đã quá hạn giữ")
    for line in db.scalars(select(m.ReservationLine).where(m.ReservationLine.group_id == group.group_id)):
        o = db.get(m.GoldenHourOffer, line.offer_id)
        assert o is not None
        ledger.add_event(
            db,
            sess.session_id,
            merchant_id=o.merchant_id,
            item_id=o.item_id,
            d=o.service_date,
            etype=PortionEventType.GH_PICKUP,
            batch=Batch.DINNER,
            qty=line.qty,
            sim_at=now,
            ref_id=str(group.group_id),
            check_free_stock=False,
        )
    group.status = ReservationStatus.PICKED_UP.value
    group.picked_up_by = by.value
    db.flush()


def close_offers(db: Session, sid: uuid.UUID, now: datetime) -> None:
    """UC-S06 (1)(2): expire holds, then close offers returning qty_remaining to free stock."""
    expire_holds(db, sid, now + timedelta(days=1))  # every remaining hold ends at close
    for o in db.scalars(
        select(m.GoldenHourOffer).where(
            m.GoldenHourOffer.session_id == sid,
            m.GoldenHourOffer.status.in_((OfferStatus.PUBLISHED.value, OfferStatus.SOLD_OUT.value)),
        )
    ):
        ledger.add_event(
            db,
            sid,
            merchant_id=o.merchant_id,
            item_id=o.item_id,
            d=o.service_date,
            etype=PortionEventType.GH_RETURN,
            batch=Batch.DINNER,
            qty=o.qty_remaining,
            sim_at=now,
            ref_id=str(o.offer_id),
        )
        o.qty_remaining = 0
        o.status = OfferStatus.CLOSED.value
    db.flush()


__all__ = ["PriceLevel"]
