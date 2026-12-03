"""Two-batch cook plan (UC-S08, UC-M05, BR-06, BR-09, BR-24, INV-07) — module T3.

κᵢ is computed once when entering P4 (before any consumption) and stored on the plan; T3 and T4
both read it. Approval validates the whole plan of a merchant at once, then cooks the lunch batch
immediately (10:00); the dinner batch is reserved and cooked at 16:00 (UC-S09).
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import asdict
from datetime import datetime
from fractions import Fraction

import numpy as np
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.cookplan import solve_cook_plan
from app.ai.scenarios import poisson_samples
from app.ai.types import CookItemIn, CookPlanIn
from app.db import models as m
from app.domain.core import GH_CONV, SCENARIOS, SHORTAGE_FACTOR, WASTE_FACTOR_P, gh_eligible, price_levels
from app.domain.enums import ApprovedBy, Batch, CookPlanStatus, ForecastTarget, PriceLevel
from app.services import forecast_service, inventory, kitchen_service, preorder_service
from app.services.errors import DomainError
from app.services.refdata import RefData
from app.services.session_service import log_ai


# ----------------------------------------------------------------------------- κ and golden-hour inputs
def unit_cost(
    db: Session, sess: m.DemoSession, ref: RefData, merchant_id: str, ingredient_id: str
) -> Fraction:
    """Quantity-weighted unit cost of usable lots at T, or the cheapest tier-1 unit price."""
    lots = inventory.usable_lots(db, sess.session_id, merchant_id, ingredient_id, sess.service_date)
    qty = sum(lt.qty_remaining for lt in lots)
    if qty > 0:
        value = sum(
            (Fraction(lt.qty_remaining * lt.total_cost_vnd, lt.qty_initial) for lt in lots), Fraction(0)
        )
        return value / qty
    offers = [
        (o.tiers[0].price_per_pack_vnd, o.pack_size) for o in ref.offers if o.ingredient_id == ingredient_id
    ]
    price, pack = inventory.cheapest_unit_price(offers)
    return Fraction(price, pack)


def kappa(db: Session, sess: m.DemoSession, ref: RefData, item_id: str) -> int:
    item = ref.items[item_id]
    total = sum(
        (per * unit_cost(db, sess, ref, item.merchant_id, j) for j, per in item.bom.items()), Fraction(0)
    )
    return math.floor(total)


def default_gh_level(levels: list[tuple[PriceLevel, int]]) -> tuple[PriceLevel, int] | None:
    """ḡ = ⌊0.7p⌋ if allowed, otherwise the highest allowed level (§7.7)."""
    for lv, price in levels:
        if lv == PriceLevel.L70:
            return lv, price
    return levels[0] if levels else None


def gh_demand_scenarios(sess: m.DemoSession, ref: RefData, item_id: str, level: PriceLevel) -> np.ndarray:
    """Gˢ(ℓ) = Poisson(β·conv(ℓ)) with the *assumed* parameters (the simulator perturbs its own)."""
    mean = ref.gh_beta.get(item_id, 0.0) * GH_CONV[level]
    return poisson_samples(mean, (sess.seed, "gh_demand", item_id, level.value), SCENARIOS)


def item_eligible(ref: RefData, setting: m.ItemSetting) -> bool:
    item = ref.items[setting.item_id]
    return gh_eligible(
        setting.golden_hour_enabled,
        ref.hold_hours[item.category],
        setting.list_price_vnd,
        setting.floor_price_vnd,
    )


# ----------------------------------------------------------------------------- recommend (UC-S08)
def plans_of(db: Session, sess: m.DemoSession, merchant_id: str) -> list[m.CookPlan]:
    return list(
        db.scalars(
            select(m.CookPlan)
            .where(
                m.CookPlan.session_id == sess.session_id,
                m.CookPlan.merchant_id == merchant_id,
                m.CookPlan.service_date == sess.service_date,
            )
            .order_by(m.CookPlan.item_id)
        )
    )


def recommend_merchant(db: Session, sess: m.DemoSession, ref: RefData, merchant_id: str) -> list[m.CookPlan]:
    sid, d = sess.session_id, sess.service_date
    walk_rows = forecast_service.stored(db, sess, ForecastTarget.WALK_IN)
    locked = preorder_service.locked_by_item(db, sid, merchant_id, d)
    items: list[CookItemIn] = []
    extra: dict[str, tuple[int, int, int, int, int, int]] = {}
    for iid in sorted(ref.items_by_merchant[merchant_id]):
        it = ref.items[iid]
        setting = db.get(m.ItemSetting, (sid, iid))
        assert setting is not None
        q = forecast_service.quantiles_of(walk_rows[iid])
        rho = ref.rho_lunch(it.category)
        w = forecast_service.walk_scenarios(sess, iid, q)
        w_l, w_d = forecast_service.split_batches(w, rho)
        cap_l, cap_d = forecast_service.batch_caps(q, rho)
        k = kappa(db, sess, ref, iid)
        lvl = default_gh_level(price_levels(setting.list_price_vnd, setting.floor_price_vnd))
        eligible = item_eligible(ref, setting) and lvl is not None
        g_price = lvl[1] if eligible and lvl is not None else 0
        g_scen = (
            tuple(int(x) for x in gh_demand_scenarios(sess, ref, iid, lvl[0]))
            if eligible and lvl is not None
            else (0,) * SCENARIOS
        )
        items.append(
            CookItemIn(
                item_id=iid,
                list_price_vnd=setting.list_price_vnd,
                gh_value_vnd=min(g_price, k) if eligible else 0,
                gh_price_vnd=g_price,
                preorder_price_vnd=setting.preorder_price_vnd,
                kappa_vnd=k,
                locked_preorders=locked.get(iid, 0),
                lunch_cap=cap_l,
                dinner_cap=cap_d,
                walk_lunch_scenarios=tuple(int(x) for x in w_l),
                walk_dinner_scenarios=tuple(int(x) for x in w_d),
                gh_scenarios=g_scen,
                bom=dict(it.bom),
                shortage_cost_vnd=round(SHORTAGE_FACTOR * setting.list_price_vnd),
                waste_penalty_vnd=round(WASTE_FACTOR_P * setting.list_price_vnd),
            )
        )
        extra[iid] = (q.p10, q.p50, q.p90, cap_l, cap_d, k)
    inv = inventory.inventory_on(db, sid, merchant_id, d)
    out = solve_cook_plan(
        CookPlanIn(tuple(items), inv, ref.merchants[merchant_id].daily_cook_capacity, sess.seed)
    )
    run_id = log_ai(
        db,
        sid,
        out.meta,
        {
            "merchant_id": merchant_id,
            "inventory": inv,
            "locked": locked,
            "kappa": {i: e[5] for i, e in extra.items()},
        },
        {"items": [asdict(x) for x in out.items]},
    )
    rows: list[m.CookPlan] = []
    for res in out.items:
        p10, p50, p90, cap_l, cap_d, k = extra[res.item_id]
        row = db.get(m.CookPlan, (sid, merchant_id, res.item_id, d)) or m.CookPlan(
            session_id=sid, merchant_id=merchant_id, item_id=res.item_id, service_date=d
        )
        row.forecast_id = walk_rows[res.item_id].forecast_id
        row.locked_preorders = locked.get(res.item_id, 0)
        row.kappa_vnd = k
        row.walk_p10, row.walk_p50, row.walk_p90 = p10, p50, p90
        row.lunch_cap, row.dinner_cap = cap_l, cap_d
        row.recommended_lunch_qty = res.lunch_qty
        row.recommended_dinner_qty = res.dinner_qty
        row.approved_lunch_qty = None
        row.approved_dinner_qty = None
        row.dinner_cooked_qty = None
        row.status = CookPlanStatus.RECOMMENDED.value
        row.approved_by = None
        row.expected_walk_sales = res.expected_walk_sales
        row.expected_gh_sales = res.expected_gh_sales
        row.expected_waste = res.expected_waste
        row.expected_profit_vnd = res.expected_profit_vnd
        row.solver_status = out.meta.solver_status or out.meta.status
        row.ai_run_id = run_id
        db.add(row)
        rows.append(row)
    db.flush()
    return rows


# ----------------------------------------------------------------------------- approve (UC-M05)
def plan_violations(
    ref: RefData,
    merchant_id: str,
    plans: list[m.CookPlan],
    qty: Mapping[str, tuple[int, int]],
    inv: Mapping[str, int],
) -> tuple[str | None, list[str]]:
    """All BR-06 / BR-09 checks at once; returns (first error code, every violation)."""
    code: str | None = None
    out: list[str] = []
    need: dict[str, int] = {}
    total = 0
    for p in plans:
        c_l, c_d = qty[p.item_id]
        name = ref.items[p.item_id].name
        if c_l < p.locked_preorders:
            out.append(f"{name}: mẻ trưa {c_l} < {p.locked_preorders} suất đặt trước đã khóa")
            code = code or "COOK_BELOW_PREORDERS"
        if c_l > p.locked_preorders + p.lunch_cap or c_d < 0 or c_d > p.dinner_cap:
            out.append(
                f"{name}: vượt giới hạn BR-06 (trưa ≤ {p.locked_preorders + p.lunch_cap}, chiều 0–{p.dinner_cap})"
            )
            code = code or "COOK_ABOVE_CAP"
        total += c_l + c_d
        for j, per in ref.items[p.item_id].bom.items():
            need[j] = need.get(j, 0) + per * (c_l + c_d)
    for j, q in sorted(need.items()):
        if q > inv.get(j, 0):
            out.append(f"Thiếu {ref.ingredients[j].name}: cần {q}, còn {inv.get(j, 0)}")
            code = code or "INGREDIENT_INSUFFICIENT"
    if total > ref.merchants[merchant_id].daily_cook_capacity:
        out.append(f"Vượt sức nấu tối đa/ngày ({total} > {ref.merchants[merchant_id].daily_cook_capacity})")
        code = code or "CAPACITY_EXCEEDED"
    return code, out


def approve(
    db: Session,
    sess: m.DemoSession,
    ref: RefData,
    merchant_id: str,
    edits: Mapping[str, tuple[int, int]] | None,
    *,
    by: ApprovedBy,
    now: datetime,
) -> list[m.CookPlan]:
    """Approve the whole plan of one merchant (one transaction) and cook the lunch batch now."""
    plans = plans_of(db, sess, merchant_id)
    if not plans:
        raise DomainError("PHASE_NOT_ALLOWED", "Chưa có kế hoạch nấu")
    if any(p.status != CookPlanStatus.RECOMMENDED.value for p in plans):
        raise DomainError("LOCKED", "Kế hoạch nấu đã được duyệt")
    qty = {p.item_id: (p.recommended_lunch_qty, p.recommended_dinner_qty) for p in plans}
    if edits:
        unknown = sorted(set(edits) - set(qty))
        if unknown:
            raise DomainError("NOT_FOUND", "Món không thuộc kế hoạch", {"items": unknown})
        qty.update(edits)
    inv = inventory.inventory_on(db, sess.session_id, merchant_id, sess.service_date)
    code, bad = plan_violations(ref, merchant_id, plans, qty, inv)
    if code:
        raise DomainError(code, "Kế hoạch nấu chưa hợp lệ", {"violations": bad})
    for p in plans:  # BR-24: ascending item_id
        p.approved_lunch_qty, p.approved_dinner_qty = qty[p.item_id]
        p.status = CookPlanStatus.APPROVED.value
        p.approved_by = by.value
        kitchen_service.cook(
            db,
            sess.session_id,
            ref,
            item_id=p.item_id,
            batch=Batch.LUNCH,
            qty=p.approved_lunch_qty,
            d=sess.service_date,
            sim_at=now,
        )
    db.flush()
    return plans


def recommend_all_and_auto_approve(db: Session, sess: m.DemoSession, ref: RefData, now: datetime) -> None:
    """UC-S08: T3 for every merchant; simulated merchants approve as recommended (§10.4)."""
    for mid in sorted(ref.merchants):
        recommend_merchant(db, sess, ref, mid)
        if mid != sess.judge_merchant_id:
            approve(db, sess, ref, mid, None, by=ApprovedBy.AUTO_AGENT, now=now)


def judge_decided(db: Session, sess: m.DemoSession) -> bool:
    plans = plans_of(db, sess, sess.judge_merchant_id)
    return bool(plans) and all(p.status == CookPlanStatus.APPROVED.value for p in plans)
