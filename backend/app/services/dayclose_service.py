"""Stock checkpoints (UC-M07, UC-M09) and the day close (UC-S06 steps 3–4, BR-20, INV-06).

Afternoon count (16:00, dinner batch only): ``expected_on_hand = free_stock + open_gh``; the
difference to the merchant's count becomes one ``count_adjust`` event.
End-of-day reconcile: in one transaction checkpoint + ``count_adjust`` + ``discard`` (exempt
from the free-stock check because it resets stock to the physical count) + day_close → final.
"""

from __future__ import annotations

import uuid
from collections.abc import Mapping
from datetime import date, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db import models as m
from app.domain.enums import (
    Batch,
    CheckpointContext,
    CheckpointSource,
    DayCloseStatus,
    PortionEventType,
    PreorderStatus,
    ReservationStatus,
)
from app.services import kitchen_service, ledger
from app.services.errors import DomainError
from app.services.refdata import RefData
from app.sim.baseline import BaselineItem


# ----------------------------------------------------------------------------- afternoon count
def afternoon_expected(db: Session, sid: uuid.UUID, item_id: str, d: date) -> int:
    return ledger.free_stock(db, sid, item_id, d, Batch.DINNER) + ledger.open_gh(db, sid, item_id, d)


def report_afternoon_counts(
    db: Session,
    sess: m.DemoSession,
    ref: RefData,
    counts: Mapping[str, int],
    *,
    source: CheckpointSource,
    now: datetime,
    ai_run_id: uuid.UUID | None = None,
) -> list[str]:
    """UC-M07: record dinner-batch counts. Returns the item_ids whose free stock changed."""
    sid, d = sess.session_id, sess.service_date
    bad: list[dict[str, object]] = []
    for iid, reported in sorted(counts.items()):
        if iid not in ref.items or (
            ref.items[iid].merchant_id != sess.judge_merchant_id and source != CheckpointSource.AGENT
        ):
            raise DomainError("NOT_FOUND", "Món không thuộc quán của bạn", {"item_id": iid})
        if reported < 0:
            raise DomainError("VALIDATION_ERROR", "Số suất không được âm", {"item_id": iid})
        reserved = ledger.open_gh(db, sid, iid, d)
        if reported < reserved:
            bad.append({"item_id": iid, "reported": reported, "reserved": reserved})
    if bad:
        raise DomainError(
            "COUNT_BELOW_RESERVED",
            "Số báo thấp hơn số suất đã giữ cho khách, vui lòng kiểm lại",
            {"items": bad},
        )
    changed: list[str] = []
    for iid, reported in sorted(counts.items()):
        expected = afternoon_expected(db, sid, iid, d)
        db.add(
            m.StockCheckpoint(
                session_id=sid,
                item_id=iid,
                context=CheckpointContext.AFTERNOON_16H.value,
                sim_at=now,
                expected_on_hand=expected,
                reported_on_hand=reported,
                source=source.value,
                ai_run_id=ai_run_id,
            )
        )
        if reported != expected:
            ledger.add_event(
                db,
                sid,
                merchant_id=ref.items[iid].merchant_id,
                item_id=iid,
                d=d,
                etype=PortionEventType.COUNT_ADJUST,
                batch=Batch.DINNER,
                qty=reported - expected,
                sim_at=now,
            )
            changed.append(iid)
    db.flush()
    return changed


# ----------------------------------------------------------------------------- day close figures
def _preorder_figures(db: Session, sid: uuid.UUID, d: date) -> dict[str, dict[str, int]]:
    out: dict[str, dict[str, int]] = {}
    rows = db.execute(
        select(
            m.Preorder.item_id,
            m.Preorder.status,
            func.sum(m.Preorder.qty),
            func.sum(m.Preorder.qty * m.Preorder.unit_price_vnd),
        )
        .where(
            m.Preorder.session_id == sid,
            m.Preorder.service_date == d,
            m.Preorder.status.in_((PreorderStatus.PICKED_UP.value, PreorderStatus.NO_SHOW.value)),
        )
        .group_by(m.Preorder.item_id, m.Preorder.status)
    ).all()
    for iid, status, qty, revenue in rows:
        f = out.setdefault(iid, {"picked": 0, "no_show": 0, "rev_picked": 0, "rev_no_show": 0})
        if status == PreorderStatus.PICKED_UP.value:
            f["picked"], f["rev_picked"] = int(qty), int(revenue)
        else:
            f["no_show"], f["rev_no_show"] = int(qty), int(revenue)
    return out


def _gh_figures(db: Session, sid: uuid.UUID, d: date) -> dict[str, dict[str, int]]:
    out: dict[str, dict[str, int]] = {}
    rows = db.execute(
        select(
            m.GoldenHourOffer.item_id,
            m.ReservationGroup.is_channel_switch,
            func.sum(m.ReservationLine.qty),
            func.sum(m.ReservationLine.qty * m.ReservationLine.unit_price_vnd),
        )
        .join(m.ReservationGroup, m.ReservationGroup.group_id == m.ReservationLine.group_id)
        .join(m.GoldenHourOffer, m.GoldenHourOffer.offer_id == m.ReservationLine.offer_id)
        .where(
            m.ReservationLine.session_id == sid,
            m.GoldenHourOffer.service_date == d,
            m.ReservationGroup.status == ReservationStatus.PICKED_UP.value,
        )
        .group_by(m.GoldenHourOffer.item_id, m.ReservationGroup.is_channel_switch)
    ).all()
    for iid, switch, qty, revenue in rows:
        f = out.setdefault(iid, {"sold": 0, "switched": 0, "revenue": 0})
        f["sold"] += int(qty)
        f["revenue"] += int(revenue)
        if switch:
            f["switched"] += int(qty)
    return out


def write_provisional(
    db: Session,
    sess: m.DemoSession,
    ref: RefData,
    *,
    baseline: Mapping[str, BaselineItem],
    true_walkins: Mapping[str, int],
) -> None:
    """UC-S06 (3): provisional day close for every item; dinner discard = ledger free stock."""
    sid, d = sess.session_id, sess.service_date
    pre = _preorder_figures(db, sid, d)
    ghf = _gh_figures(db, sid, d)
    cost = kitchen_service.cook_cost_by_item(db, sid)
    for iid in sorted(ref.items):
        it = ref.items[iid]
        setting = db.get(m.ItemSetting, (sid, iid))
        assert setting is not None
        lunch = ledger.totals(db, sid, iid, d, Batch.LUNCH)
        dinner = ledger.totals(db, sid, iid, d, Batch.DINNER)
        walk_sold = lunch.get(PortionEventType.WALK_IN_SALE) + dinner.get(PortionEventType.WALK_IN_SALE)
        p = pre.get(iid, {"picked": 0, "no_show": 0, "rev_picked": 0, "rev_no_show": 0})
        g = ghf.get(iid, {"sold": 0, "switched": 0, "revenue": 0})
        rev_walk = walk_sold * setting.list_price_vnd
        ing_cost = cost.get(iid, 0)
        b = baseline[iid]
        discarded_lunch = lunch.get(PortionEventType.DISCARD)
        discarded_dinner = ledger.free_stock(db, sid, iid, d, Batch.DINNER)
        row = db.get(m.DayClose, (sid, iid, d)) or m.DayClose(session_id=sid, item_id=iid, service_date=d)
        row.merchant_id = it.merchant_id
        row.cooked_lunch = lunch.get(PortionEventType.COOKED)
        row.cooked_dinner = dinner.get(PortionEventType.COOKED)
        row.discarded_lunch = discarded_lunch
        row.discarded_dinner = discarded_dinner
        row.discarded = discarded_lunch + discarded_dinner
        row.preorder_picked = p["picked"]
        row.no_show = p["no_show"]
        row.walk_in_sold = walk_sold
        row.gh_sold = g["sold"]
        row.gh_switched = g["switched"]
        row.status = DayCloseStatus.PROVISIONAL.value
        row.revenue_preorder_vnd = p["rev_picked"]
        row.revenue_no_show_vnd = p["rev_no_show"]
        row.revenue_walk_in_vnd = rev_walk
        row.revenue_gh_vnd = g["revenue"]
        row.ingredient_cost_vnd = ing_cost
        # §1.4: no-show revenue is excluded from the gross-profit comparison.
        row.gross_profit_vnd = p["rev_picked"] + rev_walk + g["revenue"] - ing_cost
        row.baseline_ingredient_cost_vnd = b.ingredient_cost_vnd
        row.baseline_discarded = b.discarded
        row.baseline_gross_profit_vnd = b.gross_profit_vnd
        row.walk_in_lost = true_walkins.get(iid, 0) - walk_sold - g["switched"]
        row.baseline_walk_in_lost = b.walk_in_lost
        db.add(row)
    db.flush()


def reconcile(
    db: Session,
    sess: m.DemoSession,
    ref: RefData,
    merchant_id: str,
    counts: Mapping[str, int] | None,
    *,
    source: CheckpointSource,
    now: datetime,
    ai_run_id: uuid.UUID | None = None,
) -> None:
    """UC-M09 / UC-S06 (4): one transaction per merchant. ``counts=None`` → "Đúng như sổ"."""
    sid, d = sess.session_id, sess.service_date
    rows = {
        r.item_id: r
        for r in db.scalars(
            select(m.DayClose).where(
                m.DayClose.session_id == sid,
                m.DayClose.merchant_id == merchant_id,
                m.DayClose.service_date == d,
            )
        )
    }
    if not rows:
        raise DomainError("PHASE_NOT_ALLOWED", "Chưa có tổng kết ngày")
    if any(r.status == DayCloseStatus.FINAL.value for r in rows.values()):
        raise DomainError("LOCKED", "Ngày đã được đối soát")
    items = sorted(rows)
    given = dict(counts or {})
    unknown = sorted(set(given) - set(items))
    if unknown:
        raise DomainError("NOT_FOUND", "Món không thuộc quán", {"items": unknown})
    if any(v < 0 for v in given.values()):
        raise DomainError("VALIDATION_ERROR", "Số dư không được âm")
    for iid in items:
        expected = ledger.free_stock(db, sid, iid, d, Batch.DINNER)
        reported = given.get(iid, expected)
        db.add(
            m.StockCheckpoint(
                session_id=sid,
                item_id=iid,
                context=CheckpointContext.END_OF_DAY.value,
                sim_at=now,
                expected_on_hand=expected,
                reported_on_hand=reported,
                source=source.value,
                ai_run_id=ai_run_id,
            )
        )
        if reported != expected:
            ledger.add_event(
                db,
                sid,
                merchant_id=merchant_id,
                item_id=iid,
                d=d,
                etype=PortionEventType.COUNT_ADJUST,
                batch=Batch.DINNER,
                qty=reported - expected,
                sim_at=now,
                check_free_stock=False,
            )
        ledger.add_event(
            db,
            sid,
            merchant_id=merchant_id,
            item_id=iid,
            d=d,
            etype=PortionEventType.DISCARD,
            batch=Batch.DINNER,
            qty=reported,
            sim_at=now,
            check_free_stock=False,
        )
        row = rows[iid]
        row.discarded_dinner = reported
        row.discarded = row.discarded_lunch + reported
        row.status = DayCloseStatus.FINAL.value
    db.flush()


def reconcile_agents(db: Session, sess: m.DemoSession, ref: RefData, now: datetime) -> None:
    """UC-S06 (4): simulated merchants reconcile immediately with the ledger count."""
    for mid in sorted(ref.merchants):
        if mid != sess.judge_merchant_id:
            reconcile(db, sess, ref, mid, None, source=CheckpointSource.AGENT, now=now)
