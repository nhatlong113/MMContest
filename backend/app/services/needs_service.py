"""Ingredient needs of day T (UC-S01b step 2, UC-M03, BR-13, BR-15, BR-23) — module T1.

One group-buy cycle per (session, cluster, T). Needs are recomputed whenever a merchant changes α
or its ingredient stock during P1; a recompute clears that merchant's confirmation and choice.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime
from pathlib import Path

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.ai import groupbuy
from app.ai.ingredients import DEFAULT_SERVICE_LEVEL, ingredient_needs_with_meta
from app.ai.types import MerchantNeed
from app.db import models as m
from app.domain.enums import CycleStatus, DecidedBy, ForecastTarget, ParticipationChoice
from app.services import forecast_service, inventory, preorder_service
from app.services.errors import DomainError
from app.services.refdata import RefData
from app.services.session_service import log_ai

ALLOWED_ALPHA = (0.5, 0.75, 0.9)


def cycle_of(db: Session, sess: m.DemoSession, ref: RefData) -> m.GroupbuyCycle | None:
    return db.scalar(
        select(m.GroupbuyCycle).where(
            m.GroupbuyCycle.session_id == sess.session_id,
            m.GroupbuyCycle.cluster_id == ref.cluster_id,
            m.GroupbuyCycle.service_date == sess.service_date,
        )
    )


def ensure_cycle(db: Session, sess: m.DemoSession, ref: RefData) -> m.GroupbuyCycle:
    cycle = cycle_of(db, sess, ref)
    if cycle is None:
        cycle = m.GroupbuyCycle(
            session_id=sess.session_id,
            cluster_id=ref.cluster_id,
            service_date=sess.service_date,
            status=CycleStatus.COLLECTING.value,
        )
        db.add(cycle)
        db.flush()
    return cycle


def needs_rows(db: Session, cycle: m.GroupbuyCycle, merchant_id: str) -> list[m.GroupbuyNeed]:
    return list(
        db.scalars(
            select(m.GroupbuyNeed)
            .where(m.GroupbuyNeed.cycle_id == cycle.cycle_id, m.GroupbuyNeed.merchant_id == merchant_id)
            .order_by(m.GroupbuyNeed.ingredient_id)
        )
    )


def _warnings(
    ref: RefData, merchant_id: str, inv: Mapping[str, int], buy: Mapping[str, int], seed: int
) -> list[str]:
    """UC-M03 non-blocking warnings: cold storage and ingredient budget (T2a without quotas)."""
    mr = ref.merchants[merchant_id]
    out: list[str] = []
    cold = sum(
        (inv.get(j, 0) + q) * ref.ingredients[j].storage_g_per_unit
        for j, q in buy.items()
        if ref.ingredients[j].needs_cold
    )
    if cold > mr.cold_storage_g:
        out.append(f"Vượt sức chứa lạnh: cần {cold:,} g so với {mr.cold_storage_g:,} g".replace(",", "."))
    positive = {j: q for j, q in buy.items() if q > 0}
    if positive:
        shelf = {j: ref.ingredients[j].shelf_life_days for j in positive}
        est = groupbuy.solve_standalone(MerchantNeed(merchant_id, positive, shelf), ref.offers, None, seed)
        if est.cost_vnd > mr.ingredient_budget_vnd:
            out.append(
                f"Chi phí mua riêng ước tính {est.cost_vnd:,}đ vượt ngân sách {mr.ingredient_budget_vnd:,}đ".replace(
                    ",", "."
                )
            )
    return out


def compute_needs(
    db: Session,
    sess: m.DemoSession,
    ref: RefData,
    merchant_id: str,
    *,
    alpha: float,
    data_dir: Path,
    nu: Mapping[str, float] | None = None,
) -> list[m.GroupbuyNeed]:
    """(Re)compute T1 for one merchant; clears its confirmation and participation (BR-23)."""
    if alpha not in ALLOWED_ALPHA:
        raise DomainError("VALIDATION_ERROR", "Mức phục vụ α phải là 0,5 / 0,75 / 0,9")
    cycle = ensure_cycle(db, sess, ref)
    sid, d = sess.session_id, sess.service_date
    items = sorted(ref.items_by_merchant[merchant_id])
    walk_rows = forecast_service.stored(db, sess, ForecastTarget.WALK_IN)
    nus = nu if nu is not None else forecast_service.same_day_nu(sess, ref, data_dir)
    walk = {
        i: forecast_service.walk_scenarios(sess, i, forecast_service.quantiles_of(walk_rows[i]))
        for i in items
    }
    same = {i: forecast_service.same_day_scenarios(sess, i, nus.get(i, 0.0)) for i in items}
    locked = preorder_service.locked_by_item(db, sid, merchant_id, d)
    inv = inventory.inventory_on(db, sid, merchant_id, d)
    bom = {i: ref.items[i].bom for i in items}
    needs, meta = ingredient_needs_with_meta(locked, walk, same, bom, inv, alpha)
    run_id = log_ai(
        db,
        sid,
        meta,
        {"merchant_id": merchant_id, "alpha": alpha, "locked": locked, "inventory": inv},
        {j: {"need_min": n.need_min, "need_recommended": n.need_recommended} for j, n in needs.items()},
    )
    cycle.ai_run_id = run_id
    db.execute(
        delete(m.GroupbuyNeed).where(
            m.GroupbuyNeed.cycle_id == cycle.cycle_id, m.GroupbuyNeed.merchant_id == merchant_id
        )
    )
    db.execute(
        delete(m.GroupbuyParticipation).where(
            m.GroupbuyParticipation.cycle_id == cycle.cycle_id,
            m.GroupbuyParticipation.merchant_id == merchant_id,
        )
    )
    warnings = (
        _warnings(ref, merchant_id, inv, {j: n.need_recommended for j, n in needs.items()}, sess.seed)
        if merchant_id == sess.judge_merchant_id
        else []
    )
    rows = []
    for j, n in needs.items():
        row = m.GroupbuyNeed(
            session_id=sid,
            cycle_id=cycle.cycle_id,
            merchant_id=merchant_id,
            ingredient_id=j,
            inv_usable=inv.get(j, 0),
            need_min=n.need_min,
            need_recommended=n.need_recommended,
            need_confirmed=None,
            service_level_alpha=alpha,
            confirmed_by=None,
            warnings=warnings,
        )
        db.add(row)
        rows.append(row)
    db.flush()
    return rows


def _set_participation(
    db: Session,
    sess: m.DemoSession,
    cycle: m.GroupbuyCycle,
    merchant_id: str,
    choice: ParticipationChoice,
    by: DecidedBy,
    now: datetime,
) -> None:
    row = db.get(m.GroupbuyParticipation, (cycle.cycle_id, merchant_id))
    if row is None:
        row = m.GroupbuyParticipation(
            session_id=sess.session_id, cycle_id=cycle.cycle_id, merchant_id=merchant_id
        )
        db.add(row)
    row.choice = choice.value
    row.decided_by = by.value
    row.sim_decided_at = now
    db.flush()


def compute_all_on_p1(
    db: Session, sess: m.DemoSession, ref: RefData, *, data_dir: Path, now: datetime
) -> None:
    """UC-S01b: needs for every merchant; simulated merchants confirm and join (§10.4)."""
    cycle = ensure_cycle(db, sess, ref)
    nus = forecast_service.same_day_nu(sess, ref, data_dir)
    for mid in sorted(ref.merchants):
        rows = compute_needs(db, sess, ref, mid, alpha=DEFAULT_SERVICE_LEVEL, data_dir=data_dir, nu=nus)
        if mid != sess.judge_merchant_id:
            for r in rows:
                r.need_confirmed = r.need_recommended
                r.confirmed_by = DecidedBy.AUTO_AGENT.value
            _set_participation(db, sess, cycle, mid, ParticipationChoice.GROUPBUY, DecidedBy.AUTO_AGENT, now)


def confirm(
    db: Session,
    sess: m.DemoSession,
    ref: RefData,
    *,
    choice: ParticipationChoice,
    alpha: float | None,
    confirmed: Mapping[str, int] | None,
    data_dir: Path,
    now: datetime,
    decided_by: DecidedBy = DecidedBy.MERCHANT,
) -> list[m.GroupbuyNeed]:
    """UC-M03 for the judge's merchant: one transaction (all lines or nothing)."""
    mid = sess.judge_merchant_id
    cycle = cycle_of(db, sess, ref)
    if cycle is None or cycle.status != CycleStatus.COLLECTING.value:
        raise DomainError("PHASE_NOT_ALLOWED", "Chưa/không còn ở bước xác nhận nhu cầu")
    rows = needs_rows(db, cycle, mid)
    current_alpha = rows[0].service_level_alpha if rows else DEFAULT_SERVICE_LEVEL
    if alpha is not None and alpha != current_alpha:
        rows = compute_needs(db, sess, ref, mid, alpha=alpha, data_dir=data_dir)
    values = {r.ingredient_id: r.need_recommended for r in rows}
    if confirmed:
        unknown = sorted(set(confirmed) - set(values))
        if unknown:
            raise DomainError("NOT_FOUND", "Nguyên liệu không có trong danh sách", {"ingredients": unknown})
        values.update(confirmed)
    if choice == ParticipationChoice.GROUPBUY:
        below = [
            f"{ref.ingredients[r.ingredient_id].name}: {values[r.ingredient_id]} < tối thiểu {r.need_min}"
            for r in rows
            if values[r.ingredient_id] < r.need_min
        ]
        if below:
            raise DomainError(
                "NEED_BELOW_MIN", "Số xác nhận thấp hơn nhu cầu tối thiểu (BR-13)", {"violations": below}
            )
        for r in rows:
            r.need_confirmed = values[r.ingredient_id]
            r.confirmed_by = DecidedBy.MERCHANT.value
    else:
        for r in rows:
            r.need_confirmed = None
            r.confirmed_by = None
    _set_participation(db, sess, cycle, mid, choice, decided_by, now)
    return rows


def judge_decided(db: Session, sess: m.DemoSession, ref: RefData) -> bool:
    """§2.2 rule 4 (P1): a participation row exists (and, for group buy, every line confirmed)."""
    cycle = cycle_of(db, sess, ref)
    if cycle is None:
        return False
    part = db.get(m.GroupbuyParticipation, (cycle.cycle_id, sess.judge_merchant_id))
    if part is None:
        return False
    if part.choice == ParticipationChoice.STANDALONE.value:
        return True
    return all(r.need_confirmed is not None for r in needs_rows(db, cycle, sess.judge_merchant_id))
