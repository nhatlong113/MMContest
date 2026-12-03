"""Read models of the merchant screens (shapes documented in frontend/src/api/types.ts).

Reads never write. ``not_available_yet`` is returned when the data does not exist yet (§9.2).
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api import deps
from app.db import models as m
from app.domain.core import gh_eligible, gh_window_end, price_levels
from app.domain.enums import (
    Batch,
    CheckpointContext,
    CookPlanStatus,
    DayCloseStatus,
    ReservationStatus,
)
from app.services import cookplan_service, ledger, needs_service, preorder_service
from app.services import goldenhour_service as gh
from app.services.refdata import RefData

NOT_YET: dict[str, Any] = {"status": "not_available_yet"}


def _ref() -> RefData:
    return deps.state().ref


# ----------------------------------------------------------------------------- items & settings
def items_view(db: Session, sess: m.DemoSession) -> dict[str, Any]:
    ref = _ref()
    mid = sess.judge_merchant_id
    out = []
    for iid in sorted(ref.items_by_merchant[mid]):
        it = ref.items[iid]
        s = db.get(m.ItemSetting, (sess.session_id, iid))
        assert s is not None
        out.append(
            {
                "item_id": iid,
                "name": it.name,
                "description": it.description,
                "category": it.category,
                "tags": list(it.tags),
                "is_spicy": it.is_spicy,
                "is_vegetarian": it.is_vegetarian,
                "allergens": list(it.allergens) if it.allergens is not None else None,
                "list_price_vnd": s.list_price_vnd,
                "preorder_price_vnd": s.preorder_price_vnd,
                "floor_price_vnd": s.floor_price_vnd,
                "preorder_capacity": s.preorder_capacity,
                "golden_hour_enabled": s.golden_hour_enabled,
                "golden_hour_eligible": gh_eligible(
                    s.golden_hour_enabled, ref.hold_hours[it.category], s.list_price_vnd, s.floor_price_vnd
                ),
                "preorders_received": preorder_service.capacity_used(
                    db, sess.session_id, iid, sess.service_date
                ),
            }
        )
    mr = ref.merchants[mid]
    return {
        "merchant_id": mid,
        "merchant_name": mr.name,
        "daily_cook_capacity": mr.daily_cook_capacity,
        "items": out,
    }


# ----------------------------------------------------------------------------- ingredients
def ingredients_view(db: Session, sess: m.DemoSession) -> dict[str, Any]:
    ref = _ref()
    mid = sess.judge_merchant_id
    used = sorted({j for iid in ref.items_by_merchant[mid] for j in ref.items[iid].bom})
    on = sess.service_date  # usable stock = lots still valid on day T (BR-16)
    rows = []
    for j in used:
        ing = ref.ingredients[j]
        lots = db.scalars(
            select(m.IngredientLot)
            .where(
                m.IngredientLot.session_id == sess.session_id,
                m.IngredientLot.merchant_id == mid,
                m.IngredientLot.ingredient_id == j,
                m.IngredientLot.qty_remaining > 0,
                m.IngredientLot.expiry_date >= on,
            )
            .order_by(m.IngredientLot.expiry_date, m.IngredientLot.seq)
        )
        lot_rows = [
            {
                "lot_id": str(lt.lot_id),
                "qty_remaining": lt.qty_remaining,
                "received_date": lt.received_date,
                "expiry_date": lt.expiry_date,
                "source": lt.source,
            }
            for lt in lots
        ]
        rows.append(
            {
                "ingredient_id": j,
                "name": ing.name,
                "base_unit": ing.base_unit,
                "needs_cold": ing.needs_cold,
                "shelf_life_days": ing.shelf_life_days,
                "qty_on_hand": sum(int(x["qty_remaining"]) for x in lot_rows),  # type: ignore[call-overload]
                "lots": lot_rows,
            }
        )
    catalog = [
        {
            "ingredient_id": i.ingredient_id,
            "name": i.name,
            "base_unit": i.base_unit,
            "aliases": list(i.aliases),
        }
        for i in ref.ingredients.values()
    ]
    return {"ingredients": rows, "catalog": catalog, "can_adjust": can_adjust(db, sess)}


def can_adjust(db: Session, sess: m.DemoSession) -> bool:
    """BR-23: P0–P1; at P3 only for a merchant without an ingredient order in the cycle."""
    from app.domain.enums import Phase

    phase = Phase(sess.phase)
    if phase in (Phase.P0, Phase.P1):
        return True
    if phase == Phase.P3:
        cycle = needs_service.cycle_of(db, sess, _ref())
        if cycle is None:
            return True
        has_order = db.scalar(
            select(m.GroupbuyAllocation.allocation_id)
            .join(m.GroupbuyPurchaseLine, m.GroupbuyPurchaseLine.line_id == m.GroupbuyAllocation.line_id)
            .where(
                m.GroupbuyPurchaseLine.cycle_id == cycle.cycle_id,
                m.GroupbuyAllocation.merchant_id == sess.judge_merchant_id,
            )
            .limit(1)
        )
        return has_order is None
    return False


# ----------------------------------------------------------------------------- needs (UC-M03)
def needs_view(db: Session, sess: m.DemoSession) -> dict[str, Any]:
    ref = _ref()
    cycle = needs_service.cycle_of(db, sess, ref)
    if cycle is None:
        return NOT_YET
    rows = needs_service.needs_rows(db, cycle, sess.judge_merchant_id)
    if not rows:
        return NOT_YET
    part = db.get(m.GroupbuyParticipation, (cycle.cycle_id, sess.judge_merchant_id))
    lines = [
        {
            "ingredient_id": r.ingredient_id,
            "name": ref.ingredients[r.ingredient_id].name,
            "base_unit": ref.ingredients[r.ingredient_id].base_unit,
            "inv_usable": r.inv_usable,
            "need_min": r.need_min,
            "need_recommended": r.need_recommended,
            "need_confirmed": r.need_confirmed,
            "warnings": [],
        }
        for r in rows
    ]

    def qty(v: object, unit: object) -> str:
        return f"{int(str(v)):,} {'cái' if unit == 'cai' else unit}".replace(",", ".")

    explanations = [
        f"{ln['name']}: tối thiểu {qty(ln['need_min'], ln['base_unit'])} cho suất đã khóa; đề xuất mua "
        f"{qty(ln['need_recommended'], ln['base_unit'])} (đã trừ tồn còn hạn {qty(ln['inv_usable'], ln['base_unit'])})"
        for ln in lines
        if int(str(ln["need_recommended"])) > 0
    ]
    return {
        "cycle_id": str(cycle.cycle_id),
        "service_date": cycle.service_date,
        "alpha": rows[0].service_level_alpha,
        "lines": lines,
        "participation": None
        if part is None
        else {"choice": part.choice, "decided_by": part.decided_by, "sim_decided_at": part.sim_decided_at},
        "warnings": list(rows[0].warnings or []),
        "explanations": explanations,
    }


# ----------------------------------------------------------------------------- group-buy result (UC-M04)
def groupbuy_result_view(db: Session, sess: m.DemoSession) -> dict[str, Any]:
    ref = _ref()
    cycle = needs_service.cycle_of(db, sess, ref)
    if cycle is None:
        return NOT_YET
    mid = sess.judge_merchant_id
    summary = db.get(m.GroupbuyMerchantSummary, (cycle.cycle_id, mid))
    part = db.get(m.GroupbuyParticipation, (cycle.cycle_id, mid))
    if summary is None:
        return {
            "cycle_id": str(cycle.cycle_id),
            "service_date": cycle.service_date,
            "cycle_status": cycle.status,
            "solver_status": cycle.solver_status,
            "participated": False,
            "decided_by": part.decided_by if part else None,
            "group_cost_vnd": 0,
            "standalone_cost_vnd": 0,
            "saving_vnd": 0,
            "delivery_fee_vnd": 0,
            "lines": [],
            "explanations": [
                "Quán không có đơn nguyên liệu trong chu kỳ này: dùng danh sách đi chợ (tự mua)."
            ],
        }
    pack = {(o.supplier_id, o.ingredient_id): o.pack_size for o in ref.offers}
    rows = db.execute(
        select(m.GroupbuyAllocation, m.GroupbuyPurchaseLine)
        .join(m.GroupbuyPurchaseLine, m.GroupbuyPurchaseLine.line_id == m.GroupbuyAllocation.line_id)
        .where(m.GroupbuyPurchaseLine.cycle_id == cycle.cycle_id, m.GroupbuyAllocation.merchant_id == mid)
        .order_by(m.GroupbuyPurchaseLine.ingredient_id, m.GroupbuyPurchaseLine.supplier_id)
    ).all()
    suppliers = {s.supplier_id: s.name for s in db.scalars(select(m.Supplier))}
    lines = [
        {
            "ingredient_id": ln.ingredient_id,
            "ingredient_name": ref.ingredients[ln.ingredient_id].name,
            "base_unit": ref.ingredients[ln.ingredient_id].base_unit,
            "supplier_id": ln.supplier_id,
            "supplier_name": suppliers.get(ln.supplier_id, ln.supplier_id),
            "mode": ln.mode,
            "tier_no": ln.tier_no,
            "packs": a.packs,
            "pack_size": pack[(ln.supplier_id, ln.ingredient_id)],
            "qty_base": a.qty_base,
            "price_per_pack_vnd": ln.price_per_pack_vnd,
            "cost_vnd": a.cost_vnd,
        }
        for a, ln in rows
    ]
    explanations: list[str] = []
    if cycle.ai_run_id is not None:
        run = db.get(m.AiRun, cycle.ai_run_id)
        if run is not None:
            explanations = [e for e in run.output.get("explanations", []) if isinstance(e, str)]
    saving = summary.saving_vnd
    explanations.append(
        f"Tiết kiệm {saving:,}đ so với tự mua riêng (luôn ≥ 0đ, BR-14).".replace(",", ".")
        if summary.participated
        else "Quán chọn tự mua riêng: chi phí bằng chi phí mua riêng."
    )
    return {
        "cycle_id": str(cycle.cycle_id),
        "service_date": cycle.service_date,
        "cycle_status": cycle.status,
        "solver_status": cycle.solver_status,
        "participated": summary.participated,
        "decided_by": part.decided_by if part else None,
        "group_cost_vnd": summary.group_cost_vnd,
        "standalone_cost_vnd": summary.standalone_cost_vnd,
        "saving_vnd": saving,
        "delivery_fee_vnd": summary.delivery_fee_vnd,
        "lines": lines,
        "explanations": explanations,
    }


# ----------------------------------------------------------------------------- cook plan (UC-M05)
def cook_plan_view(db: Session, sess: m.DemoSession) -> dict[str, Any]:
    ref = _ref()
    plans = cookplan_service.plans_of(db, sess, sess.judge_merchant_id)
    if not plans:
        return NOT_YET
    items = []
    for p in plans:
        name = ref.items[p.item_id].name
        items.append(
            {
                "item_id": p.item_id,
                "name": name,
                "locked_preorders": p.locked_preorders,
                "walk_p10": p.walk_p10,
                "walk_p50": p.walk_p50,
                "walk_p90": p.walk_p90,
                "lunch_min": p.locked_preorders,
                "lunch_max": p.locked_preorders + p.lunch_cap,
                "dinner_max": p.dinner_cap,
                "recommended_lunch_qty": p.recommended_lunch_qty,
                "recommended_dinner_qty": p.recommended_dinner_qty,
                "approved_lunch_qty": p.approved_lunch_qty,
                "approved_dinner_qty": p.approved_dinner_qty,
                "dinner_cooked_qty": p.dinner_cooked_qty,
                "expected_walk_sales": p.expected_walk_sales,
                "expected_gh_sales": p.expected_gh_sales,
                "expected_waste": p.expected_waste,
                "expected_profit_vnd": p.expected_profit_vnd,
                "status": p.status,
                "approved_by": p.approved_by,
            }
        )
    explanations = [
        f"{it['name']}: {it['locked_preorders']} suất đặt trước + dự báo khách vãng lai "
        f"{it['walk_p10']}–{it['walk_p90']} (giữa {it['walk_p50']}) → đề xuất mẻ trưa {it['recommended_lunch_qty']}, "
        f"mẻ chiều {it['recommended_dinner_qty']}; dư kỳ vọng {it['expected_waste']} suất"
        for it in items
    ]
    approved = all(p.status == CookPlanStatus.APPROVED.value for p in plans)
    return {
        "service_date": sess.service_date,
        "plan_status": "approved" if approved else "recommended",
        "solver_status": plans[0].solver_status,
        "daily_cook_capacity": ref.merchants[sess.judge_merchant_id].daily_cook_capacity,
        "items": items,
        "explanations": explanations,
    }


# ----------------------------------------------------------------------------- stock expected (UC-M07, M09)
def stock_expected_view(db: Session, sess: m.DemoSession, context: CheckpointContext) -> dict[str, Any]:
    ref = _ref()
    sid, d = sess.session_id, sess.service_date
    items = []
    for iid in sorted(ref.items_by_merchant[sess.judge_merchant_id]):
        free = ledger.free_stock(db, sid, iid, d, Batch.DINNER)
        open_gh = ledger.open_gh(db, sid, iid, d)
        last = db.scalar(
            select(m.StockCheckpoint)
            .where(
                m.StockCheckpoint.session_id == sid,
                m.StockCheckpoint.item_id == iid,
                m.StockCheckpoint.context == context.value,
            )
            .order_by(m.StockCheckpoint.sim_at.desc())
            .limit(1)
        )
        items.append(
            {
                "item_id": iid,
                "name": ref.items[iid].name,
                "expected_on_hand": free + open_gh,
                "free_stock": free,
                "open_preorders": 0,
                "open_gh": open_gh,
                "reported_on_hand": last.reported_on_hand if last else None,
            }
        )
    reconciled = False
    if context == CheckpointContext.END_OF_DAY:
        rows = list(
            db.scalars(
                select(m.DayClose).where(
                    m.DayClose.session_id == sid, m.DayClose.merchant_id == sess.judge_merchant_id
                )
            )
        )
        reconciled = bool(rows) and all(r.status == DayCloseStatus.FINAL.value for r in rows)
    return {"context": context.value, "items": items, "reconciled": reconciled}


# ----------------------------------------------------------------------------- golden hour (UC-M08)
def offer_dict(db: Session, o: m.GoldenHourOffer) -> dict[str, Any]:
    held = picked = 0
    for line, group in db.execute(
        select(m.ReservationLine, m.ReservationGroup)
        .join(m.ReservationGroup, m.ReservationGroup.group_id == m.ReservationLine.group_id)
        .where(m.ReservationLine.offer_id == o.offer_id)
    ).all():
        if group.status == ReservationStatus.HELD.value:
            held += line.qty
        elif group.status == ReservationStatus.PICKED_UP.value:
            picked += line.qty
    return {
        "offer_id": str(o.offer_id),
        "rec_id": str(o.rec_id),
        "item_id": o.item_id,
        "name": _ref().items[o.item_id].name,
        "qty_total": o.qty_total,
        "qty_remaining": o.qty_remaining,
        "price_vnd": o.price_vnd,
        "price_level": o.price_level,
        "list_price_vnd": o.list_price_vnd,
        "window_start": o.window_start,
        "window_end": o.window_end,
        "status": o.status,
        "held_qty": held,
        "picked_up_qty": picked,
    }


def _rec_dict(rec: m.GoldenHourRecommendation, name: str) -> dict[str, Any]:
    options = list(rec.options)
    no_release = next((o for o in options if o["k"] == 0), None)
    if rec.recommended_k > 0:
        best = options[0]
        expl = [
            f"{name}: còn {rec.free_stock} suất mẻ chiều; đề xuất mở {rec.recommended_k} suất giá "
            f"{rec.recommended_price_vnd:,}đ ({rec.recommended_price_level}) từ 18:00 — doanh thu kỳ vọng "
            f"{best['exp_revenue_vnd']:,}đ, dư kỳ vọng {best['exp_waste']} suất".replace(",", ".")
        ]
    else:
        expl = [f"{name}: dự báo bán hết giá gốc hoặc không còn suất dư — đề xuất không mở giờ vàng"]
    return {
        "rec_id": str(rec.rec_id),
        "seq": rec.seq,
        "free_stock": rec.free_stock,
        "recommended": {
            "k": rec.recommended_k,
            "price_level": rec.recommended_price_level,
            "price_vnd": rec.recommended_price_vnd,
        },
        "options": options,
        "no_release": no_release,
        "decision": rec.decision,
        "explanations": expl,
    }


def gh_recommendations_view(db: Session, sess: m.DemoSession) -> dict[str, Any]:
    ref = _ref()
    sid, d = sess.session_id, sess.service_date
    out = []
    any_rec = False
    for iid in sorted(ref.items_by_merchant[sess.judge_merchant_id]):
        it = ref.items[iid]
        s = db.get(m.ItemSetting, (sid, iid))
        assert s is not None
        eligible = cookplan_service.item_eligible(ref, s)
        reason = None
        if not eligible:
            reason = (
                "Món đã tắt giờ vàng"
                if not s.golden_hour_enabled
                else "Giá sàn cao hơn mọi mức giảm cho phép (BR-02/BR-04)"
            )
        rec = gh.latest_rec(db, sid, iid, d)
        any_rec = any_rec or rec is not None
        offer = gh.active_offer(db, sid, iid, d)
        out.append(
            {
                "item_id": iid,
                "name": it.name,
                "list_price_vnd": s.list_price_vnd,
                "floor_price_vnd": s.floor_price_vnd,
                "eligible": eligible,
                "ineligible_reason": reason,
                "price_levels": [
                    {"price_level": lv.value, "price_vnd": p}
                    for lv, p in price_levels(s.list_price_vnd, s.floor_price_vnd)
                ],
                "window_end": gh_window_end(d, ref.hold_hours[it.category]) if eligible else None,
                "recommendation": _rec_dict(rec, it.name) if rec is not None else None,
                "active_offer": offer_dict(db, offer) if offer is not None else None,
            }
        )
    if not any_rec:
        return NOT_YET
    return {"service_date": d, "items": out}


def gh_offers_view(db: Session, sess: m.DemoSession) -> dict[str, Any]:
    offers = db.scalars(
        select(m.GoldenHourOffer)
        .where(
            m.GoldenHourOffer.session_id == sess.session_id,
            m.GoldenHourOffer.merchant_id == sess.judge_merchant_id,
        )
        .order_by(m.GoldenHourOffer.item_id)
    )
    return {"offers": [offer_dict(db, o) for o in offers]}


# ----------------------------------------------------------------------------- day summary (UC-M09)
DAY_FIELDS = (
    "cooked_lunch",
    "cooked_dinner",
    "preorder_picked",
    "no_show",
    "walk_in_sold",
    "gh_sold",
    "gh_switched",
    "discarded_lunch",
    "discarded_dinner",
    "discarded",
    "revenue_preorder_vnd",
    "revenue_no_show_vnd",
    "revenue_walk_in_vnd",
    "revenue_gh_vnd",
    "ingredient_cost_vnd",
    "gross_profit_vnd",
    "walk_in_lost",
    "baseline_discarded",
    "baseline_gross_profit_vnd",
    "baseline_walk_in_lost",
    "baseline_ingredient_cost_vnd",
)


def day_summary_view(db: Session, sess: m.DemoSession) -> dict[str, Any]:
    ref = _ref()
    rows = list(
        db.scalars(
            select(m.DayClose)
            .where(m.DayClose.session_id == sess.session_id, m.DayClose.merchant_id == sess.judge_merchant_id)
            .order_by(m.DayClose.item_id)
        )
    )
    if not rows:
        return NOT_YET
    items = [
        {"item_id": r.item_id, "name": ref.items[r.item_id].name, **{f: getattr(r, f) for f in DAY_FIELDS}}
        for r in rows
    ]

    def total(field: str) -> int:
        return sum(int(getattr(r, field)) for r in rows)

    cluster = list(db.scalars(select(m.DayClose).where(m.DayClose.session_id == sess.session_id)))

    def ctotal(field: str) -> int:
        return sum(int(getattr(r, field)) for r in cluster)

    def star(get: Any) -> dict[str, Any]:
        north = {
            "portions_saved": get("baseline_discarded") - get("discarded"),
            "discarded": get("discarded"),
            "baseline_discarded": get("baseline_discarded"),
            "walk_in_lost": get("walk_in_lost"),
            "baseline_walk_in_lost": get("baseline_walk_in_lost"),
            "gross_profit_vnd": get("gross_profit_vnd"),
            "baseline_gross_profit_vnd": get("baseline_gross_profit_vnd"),
        }
        north["guards_ok"] = (
            north["walk_in_lost"] <= north["baseline_walk_in_lost"]
            and north["gross_profit_vnd"] >= north["baseline_gross_profit_vnd"]
        )
        return north

    cycle = needs_service.cycle_of(db, sess, ref)
    saving = 0
    if cycle is not None:
        s = db.get(m.GroupbuyMerchantSummary, (cycle.cycle_id, sess.judge_merchant_id))
        saving = s.saving_vnd if s else 0
    expired_cost = _expired_cost(db, sess)
    final = all(r.status == DayCloseStatus.FINAL.value for r in rows)
    return {
        "service_date": sess.service_date,
        "close_status": "final" if final else "provisional",
        "items": items,
        "totals": {f: total(f) for f in DAY_FIELDS},
        "north_star": star(total),
        "cluster_north_star": star(ctotal),
        "groupbuy_saving_vnd": saving,
        "ingredient_waste_vnd": expired_cost,
        "discard_rate": total("discarded") / cooked
        if (cooked := total("cooked_lunch") + total("cooked_dinner"))
        else None,
        "channel_switch_rate": total("gh_switched") / total("gh_sold") if total("gh_sold") else None,
        "explanations": _day_explanations(star(total)),
        "label": "Kết quả mô phỏng, không phải số liệu thực tế",
        "note": None if final else "Chưa đối soát: số bỏ đi đang theo sổ sách",
    }


def _day_explanations(north: dict[str, Any]) -> list[str]:
    """Template sentences (BR-21) for the North Star card; numbers come from day_close only."""
    saved = north["portions_saved"]
    out = [
        f"Suất bỏ đi: {north['discarded']} so với {north['baseline_discarded']} theo cách làm thông thường (mô phỏng)",
        f"Khách bị lỡ: {north['walk_in_lost']} so với {north['baseline_walk_in_lost']}",
        f"Lãi gộp: {north['gross_profit_vnd']:,}đ so với {north['baseline_gross_profit_vnd']:,}đ".replace(
            ",", "."
        ),
    ]
    if saved > 0 and north["guards_ok"]:
        out.append(f"Giảm {saved} suất bỏ đi mà không làm mất khách hay giảm lãi.")
    elif saved > 0:
        out.append("Bỏ đi ít hơn nhưng chỉ số chặn chưa đạt: không công bố giảm lãng phí.")
    return out


def _expired_cost(db: Session, sess: m.DemoSession) -> int:
    from sqlalchemy import func

    from app.domain.enums import MovementReason

    total = db.scalar(
        select(func.coalesce(func.sum(m.InventoryMovement.cost_vnd), 0))
        .join(m.IngredientLot, m.IngredientLot.lot_id == m.InventoryMovement.lot_id)
        .where(
            m.InventoryMovement.session_id == sess.session_id,
            m.InventoryMovement.reason == MovementReason.EXPIRED.value,
            m.IngredientLot.merchant_id == sess.judge_merchant_id,
        )
    )
    return int(total or 0)


# ----------------------------------------------------------------------------- decisions
def decision_payload(db: Session, sess: m.DemoSession, kind: str) -> dict[str, Any]:
    if kind == "needs":
        return needs_view(db, sess)
    if kind == "cook_plan":
        return cook_plan_view(db, sess)
    return gh_recommendations_view(db, sess)
