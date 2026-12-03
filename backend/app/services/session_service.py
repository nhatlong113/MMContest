"""Demo session lifecycle (UC-C01): create, initialise, reset, pickup codes, notifications, AI logs."""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.ai.types import RunMeta
from app.db import models as m
from app.db.base import Base
from app.domain.core import CLOCK, SERVICE_DATE, default_item_settings, rng_for
from app.domain.enums import (
    LotSource,
    MovementReason,
    PaymentStatus,
    Phase,
    PickupOwner,
    PreorderSource,
    PreorderStatus,
)
from app.services import inventory
from app.services.refdata import RefData

JUDGE_MERCHANT = "M01"
JUDGE_BUYER = "minh"
PICKUP_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"

# Children first (explicit deletes keep reset portable across SQLite/PostgreSQL).
SESSION_TABLES: list[type[Base]] = [
    m.ReservationLine,
    m.ReservationGroup,
    m.GoldenHourOffer,
    m.GoldenHourRecommendation,
    m.StockCheckpoint,
    m.PortionEvent,
    m.CookPlan,
    m.Forecast,
    m.GroupbuyAllocation,
    m.GroupbuyPurchaseLine,
    m.GroupbuyMerchantSummary,
    m.GroupbuyParticipation,
    m.GroupbuyNeed,
    m.GroupbuyCycle,
    m.Preorder,
    m.MealPlanProposal,
    m.MealPlan,
    m.InventoryMovement,
    m.IngredientLot,
    m.ItemSetting,
    m.MerchantSetting,
    m.PickupCode,
    m.DayClose,
    m.BaselineResult,
    m.Notification,
    m.IdempotencyRecord,
    m.AiRun,
]


def utcnow() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)  # naive UTC by convention (§8 models docstring)


def new_pickup_code(db: Session, sess: m.DemoSession, owner: PickupOwner, owner_id: uuid.UUID) -> str:
    n = int(
        db.scalar(
            select(func.count()).select_from(m.PickupCode).where(m.PickupCode.session_id == sess.session_id)
        )
        or 0
    )
    attempt = 0
    while True:
        g = rng_for(sess.seed, "pickup_code", n, attempt)
        code = "".join(PICKUP_ALPHABET[int(i)] for i in g.integers(0, len(PICKUP_ALPHABET), size=6))
        if db.get(m.PickupCode, (sess.session_id, code)) is None:
            db.add(
                m.PickupCode(session_id=sess.session_id, code=code, owner_type=owner.value, owner_id=owner_id)
            )
            db.flush()
            return code
        attempt += 1


def notify(db: Session, sess: m.DemoSession, text: str, sim_at: datetime | None = None) -> None:
    seq = int(
        db.scalar(
            select(func.coalesce(func.max(m.Notification.seq), 0)).where(
                m.Notification.session_id == sess.session_id
            )
        )
        or 0
    )
    db.add(m.Notification(session_id=sess.session_id, sim_at=sim_at or sess.sim_now, text=text, seq=seq + 1))


def log_ai(db: Session, sid: uuid.UUID, meta: RunMeta, inp: dict[str, Any], out: dict[str, Any]) -> uuid.UUID:
    run = m.AiRun(
        session_id=sid,
        module=meta.module,
        input=inp,
        output=out,
        status=meta.status,
        model_version=meta.model_version,
        latency_ms=meta.latency_ms,
        fallback_used=meta.fallback_used,
        created_at=utcnow(),
    )
    db.add(run)
    db.flush()
    return run.run_id


def bump_version(sess: m.DemoSession) -> None:
    sess.version += 1


def _initialise(db: Session, sess: m.DemoSession, ref: RefData) -> None:
    sid = sess.session_id
    p0 = CLOCK[0].sim_at
    for mid, mr in ref.merchants.items():
        db.add(
            m.MerchantSetting(
                session_id=sid, merchant_id=mid, auto_standalone_if_unconfirmed=mr.default_auto_standalone
            )
        )
        items = ref.items_by_merchant[mid]
        for iid in items:
            it = ref.items[iid]
            p_pre, f, cap = default_item_settings(
                it.default_list_price_vnd, mr.daily_cook_capacity, len(items)
            )
            db.add(
                m.ItemSetting(
                    session_id=sid,
                    item_id=iid,
                    list_price_vnd=it.default_list_price_vnd,
                    preorder_price_vnd=p_pre,
                    floor_price_vnd=f,
                    preorder_capacity=cap,
                    golden_hour_enabled=True,
                )
            )
    db.flush()
    for lot in sorted(ref.seed_lots, key=lambda x: (str(x["merchant_id"]), str(x["ingredient_id"]))):
        ing = ref.ingredients[str(lot["ingredient_id"])]
        inventory.add_lot(
            db,
            sid,
            merchant_id=str(lot["merchant_id"]),
            ingredient_id=ing.ingredient_id,
            qty=int(lot["qty"]),  # type: ignore[call-overload]
            total_cost_vnd=int(lot["total_cost_vnd"]),  # type: ignore[call-overload]
            received=date.fromisoformat(str(lot["received_date"])),
            shelf_life_days=ing.shelf_life_days,
            source=LotSource.SEED,
            reason=MovementReason.SEED,
            sim_at=p0,
            expiry=date.fromisoformat(str(lot["expiry_date"])),
        )
    for p in sorted(ref.seed_preorders, key=lambda x: (str(x["item_id"]), str(x["buyer_id"]))):
        pid = uuid.uuid4()
        code = new_pickup_code(db, sess, PickupOwner.PREORDER, pid)
        db.add(
            m.Preorder(
                preorder_id=pid,
                session_id=sid,
                buyer_id=str(p["buyer_id"]),
                merchant_id=str(p["merchant_id"]),
                item_id=str(p["item_id"]),
                plan_id=None,
                service_date=date.fromisoformat(str(p["service_date"])),
                qty=int(p["qty"]),  # type: ignore[call-overload]
                unit_price_vnd=int(p["unit_price_vnd"]),  # type: ignore[call-overload]
                list_price_vnd=int(p["list_price_vnd"]),  # type: ignore[call-overload]
                source=PreorderSource.SEED.value,
                status=PreorderStatus.HELD.value,
                pickup_code=code,
                idempotency_key=f"seed:{p['buyer_id']}:{p['service_date']}",
                payment_status=PaymentStatus.SIMULATED_PAID.value,
                sim_created_at=p0,
            )
        )
    notify(db, sess, "Phiên dùng thử mới: Thứ Tư 09/12/2026, 18:00 (giờ mô phỏng). Dữ liệu là giả lập.", p0)
    db.flush()


def create_session(db: Session, ref: RefData, seed: int, idempotency_key: str | None) -> m.DemoSession:
    if idempotency_key:
        existing = db.get(m.SessionCreation, idempotency_key)
        if existing is not None:
            sess = db.get(m.DemoSession, existing.session_id)
            if sess is not None:
                return sess
    now = utcnow()
    sess = m.DemoSession(
        seed=seed,
        service_date=SERVICE_DATE,
        sim_now=CLOCK[0].sim_at,
        phase=Phase.P0.value,
        step=None,
        advancing=False,
        version=0,
        epoch=0,
        judge_merchant_id=JUDGE_MERCHANT,
        judge_buyer_id=JUDGE_BUYER,
        created_at=now,
        last_seen_at=now,
    )
    db.add(sess)
    db.flush()
    if idempotency_key:
        db.add(m.SessionCreation(idempotency_key=idempotency_key, session_id=sess.session_id, created_at=now))
    _initialise(db, sess, ref)
    return sess


def reset_session(db: Session, sess: m.DemoSession, ref: RefData) -> m.DemoSession:
    for model in SESSION_TABLES:
        db.execute(delete(model).where(model.__table__.c.session_id == sess.session_id))
    sess.epoch += 1
    sess.version += 1
    sess.phase = Phase.P0.value
    sess.step = None
    sess.sim_now = CLOCK[0].sim_at
    sess.advancing = False
    sess.advancing_since = None
    db.flush()
    _initialise(db, sess, ref)
    return sess


def purge_expired(db: Session, ttl_hours: int) -> int:
    """Delete sessions idle for more than ttl_hours (real time)."""
    cutoff = utcnow() - timedelta(hours=ttl_hours)
    ids = list(db.scalars(select(m.DemoSession.session_id).where(m.DemoSession.last_seen_at < cutoff)))
    for sid in ids:
        for model in SESSION_TABLES:
            db.execute(delete(model).where(model.__table__.c.session_id == sid))
        db.execute(delete(m.DemoSession).where(m.DemoSession.session_id == sid))
    return len(ids)
