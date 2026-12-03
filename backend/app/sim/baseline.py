"""Shadow world of the "usual way" (§10.5) on the same hidden demand as the system world.

Per merchant:
  * cook quantities from the 7-day mean of observed total sales (T−8…T−2), two batches,
    lunch = ceil(m·ρ_L·f), dinner = ceil(m·(1−ρ_L)·f), scaled to the cooking capacity with
    largest remainders (tie → smaller item_id, then lunch first);
  * ingredients bought with the T2a solution (standalone, same supplier quotas) for
    max(0, Σ BOM × cooked − usable start-of-day stock);
  * FEFO costing on a *shadow copy* of the start-of-day lots + baseline lots, with the same lot
    order and rounding rules as the system world (BR-16);
  * customers: true walk-ins first, then each pre-order of day T that is picked up in the system
    world becomes one walk-in customer during 11:00–13:30; no golden hour; leftovers discarded.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.ai.types import MerchantNeed, StandaloneResult, SupplierOfferIn
from app.db import models as m
from app.domain.enums import Batch, LotSource, PreorderStatus
from app.services.refdata import RefData
from app.sim.market import batch_for, day_slots, pickup_time, walkin_demand
from app.sim.truth import even_split

DEFAULT_COOK_FACTOR = 1.1
PICKUP_HOURS = (11, 12, 13)

StandaloneSolver = Callable[
    [MerchantNeed, list[SupplierOfferIn], dict[tuple[str, str], int] | None, int], StandaloneResult
]


# ----------------------------------------------------------------------------- cook quantities
def mean_recent_sales(db: Session, item_id: str, d: date) -> float:
    """Mean of total observed sales (all channels) over T−8…T−2 (7 days)."""
    start, end = d - timedelta(days=8), d - timedelta(days=2)
    total = db.scalar(
        select(func.coalesce(func.sum(m.SalesHistory.qty_sold), 0)).where(
            m.SalesHistory.item_id == item_id, m.SalesHistory.date >= start, m.SalesHistory.date <= end
        )
    )
    return int(total or 0) / 7.0


def scale_to_capacity(qty: Mapping[tuple[str, Batch], int], capacity: int) -> dict[tuple[str, Batch], int]:
    """Largest-remainder scaling of all (item, batch) quantities of one merchant to ``capacity``."""
    total = sum(qty.values())
    if total <= capacity:
        return dict(qty)
    keys = sorted(qty, key=lambda k: (k[0], 0 if k[1] == Batch.LUNCH else 1))
    out = {k: qty[k] * capacity // total for k in keys}
    rest = capacity - sum(out.values())
    order = sorted(
        keys, key=lambda k: (-((qty[k] * capacity) % total), k[0], 0 if k[1] == Batch.LUNCH else 1)
    )
    for k in order[:rest]:
        out[k] += 1
    return out


def baseline_cook_plan(
    db: Session, ref: RefData, merchant_id: str, d: date, factor: float = DEFAULT_COOK_FACTOR
) -> dict[tuple[str, Batch], int]:
    raw: dict[tuple[str, Batch], int] = {}
    for iid in ref.items_by_merchant[merchant_id]:
        mean = mean_recent_sales(db, iid, d)
        rho = ref.rho_lunch(ref.items[iid].category)
        raw[(iid, Batch.LUNCH)] = math.ceil(round(mean * rho * factor, 9))
        raw[(iid, Batch.DINNER)] = math.ceil(round(mean * (1.0 - rho) * factor, 9))
    return scale_to_capacity(raw, ref.merchants[merchant_id].daily_cook_capacity)


# ----------------------------------------------------------------------------- shadow FEFO
@dataclass
class ShadowLot:
    expiry: date
    received: date
    seq: int
    qty_initial: int
    total_cost_vnd: int
    qty_remaining: int
    spent_vnd: int = 0

    def take(self, qty: int) -> int:
        """Same costing as services.inventory: proportional floor, remainder when emptied."""
        cost = (
            self.total_cost_vnd - self.spent_vnd
            if qty == self.qty_remaining
            else qty * self.total_cost_vnd // self.qty_initial
        )
        self.qty_remaining -= qty
        self.spent_vnd += cost
        return cost


@dataclass
class ShadowStore:
    lots: dict[str, list[ShadowLot]] = field(default_factory=dict)  # ingredient_id -> lots

    def usable(self, ing: str, on: date) -> list[ShadowLot]:
        lots = [lt for lt in self.lots.get(ing, []) if lt.qty_remaining > 0 and lt.expiry >= on]
        return sorted(lots, key=lambda lt: (lt.expiry, lt.received, lt.seq))

    def stock(self, ing: str, on: date) -> int:
        return sum(lt.qty_remaining for lt in self.usable(ing, on))

    def take(self, ing: str, qty: int, on: date) -> int:
        left, cost = qty, 0
        for lot in self.usable(ing, on):
            if left == 0:
                break
            part = min(left, lot.qty_remaining)
            cost += lot.take(part)
            left -= part
        if left > 0:  # cannot happen: purchases cover Σ BOM × cooked
            raise RuntimeError(f"baseline shadow stock short of {ing} by {left}")
        return cost


def start_of_day_store(
    db: Session, sess: m.DemoSession, merchant_id: str, snapshot_at: datetime
) -> ShadowStore:
    """Lots that existed before deliveries, with quantity and spent cost as of ``snapshot_at``."""
    store = ShadowStore()
    lots = db.scalars(
        select(m.IngredientLot)
        .where(
            m.IngredientLot.session_id == sess.session_id,
            m.IngredientLot.merchant_id == merchant_id,
            m.IngredientLot.source.not_in((LotSource.GROUPBUY.value, LotSource.STANDALONE.value)),
            m.IngredientLot.expiry_date >= sess.service_date,
        )
        .order_by(m.IngredientLot.seq)
    )
    for lot in lots:
        moves = db.execute(
            select(m.InventoryMovement.qty_delta, m.InventoryMovement.cost_vnd).where(
                m.InventoryMovement.lot_id == lot.lot_id, m.InventoryMovement.sim_at <= snapshot_at
            )
        ).all()
        if not moves:
            continue  # lot created after the snapshot
        qty = sum(int(q) for q, _ in moves)
        spent = sum(int(c) for q, c in moves if int(q) < 0)
        if qty > 0:
            store.lots.setdefault(lot.ingredient_id, []).append(
                ShadowLot(
                    lot.expiry_date,
                    lot.received_date,
                    lot.seq,
                    lot.qty_initial,
                    lot.total_cost_vnd,
                    qty,
                    spent,
                )
            )
    return store


# ----------------------------------------------------------------------------- result
@dataclass(frozen=True)
class BaselineItem:
    item_id: str
    cooked_lunch: int
    cooked_dinner: int
    sold_walk_in: int
    sold_converted_preorder: int
    discarded: int
    revenue_vnd: int
    ingredient_cost_vnd: int
    walk_in_lost: int  # every unserved customer: true walk-ins + converted pre-order customers

    @property
    def gross_profit_vnd(self) -> int:
        return self.revenue_vnd - self.ingredient_cost_vnd


def _converted_preorders(db: Session, sess: m.DemoSession, ref: RefData) -> dict[str, int]:
    """Pre-orders of day T that are picked up in the system world (same p_pickup draws)."""
    out: dict[str, int] = {}
    for p in db.scalars(
        select(m.Preorder).where(
            m.Preorder.session_id == sess.session_id,
            m.Preorder.service_date == sess.service_date,
            m.Preorder.status.in_(
                (PreorderStatus.LOCKED.value, PreorderStatus.PICKED_UP.value, PreorderStatus.NO_SHOW.value)
            ),
        )
    ):
        shows = p.buyer_id == sess.judge_buyer_id or pickup_time(sess, p, ref.p_pickup_mean) is not None
        if shows:
            out[p.item_id] = out.get(p.item_id, 0) + p.qty
    return out


def run_baseline(
    db: Session,
    sess: m.DemoSession,
    ref: RefData,
    *,
    quotas: Mapping[str, dict[tuple[str, str], int]],
    solve_standalone: StandaloneSolver,
    snapshot_at: datetime,
    factor: float = DEFAULT_COOK_FACTOR,
) -> dict[str, BaselineItem]:
    d = sess.service_date
    demand = walkin_demand(db, sess, ref)
    converted = _converted_preorders(db, sess, ref)
    out: dict[str, BaselineItem] = {}
    for mid in sorted(ref.merchants):
        items = sorted(ref.items_by_merchant[mid])
        plan = baseline_cook_plan(db, ref, mid, d, factor)
        store = start_of_day_store(db, sess, mid, snapshot_at)
        # ---- purchase (T2a, same quotas)
        need: dict[str, int] = {}
        for iid in items:
            portions = plan[(iid, Batch.LUNCH)] + plan[(iid, Batch.DINNER)]
            for ing, per in ref.items[iid].bom.items():
                need[ing] = need.get(ing, 0) + per * portions
        buy = {ing: max(0, q - store.stock(ing, d)) for ing, q in sorted(need.items())}
        shelf = {ing: ref.ingredients[ing].shelf_life_days for ing in buy}
        result = solve_standalone(
            MerchantNeed(mid, {k: v for k, v in buy.items() if v > 0}, shelf),
            ref.offers,
            dict(quotas.get(mid, {})),
            sess.seed,
        )
        pack = {(o.supplier_id, o.ingredient_id): o.pack_size for o in ref.offers}
        next_seq = 1 + max((lt.seq for lots in store.lots.values() for lt in lots), default=0)
        lines = sorted(
            result.lines,
            key=lambda ln: (
                ln.ingredient_id,
                ln.price_per_pack_vnd / pack[(ln.supplier_id, ln.ingredient_id)],
                ln.supplier_id,
            ),
        )
        for ln in lines:
            qty = ln.packs * pack[(ln.supplier_id, ln.ingredient_id)]
            store.lots.setdefault(ln.ingredient_id, []).append(
                ShadowLot(
                    expiry=d + timedelta(days=ref.ingredients[ln.ingredient_id].shelf_life_days - 1),
                    received=d,
                    seq=next_seq,
                    qty_initial=qty,
                    total_cost_vnd=ln.packs * ln.price_per_pack_vnd,
                    qty_remaining=qty,
                )
            )
            next_seq += 1
        # ---- cook (BR-24 order: lunch at 10:00 then dinner at 16:00, item_id ascending)
        cost = dict.fromkeys(items, 0)
        for batch in (Batch.LUNCH, Batch.DINNER):
            for iid in items:
                q = plan[(iid, batch)]
                for ing in sorted(ref.items[iid].bom):
                    cost[iid] += store.take(ing, ref.items[iid].bom[ing] * q, d) if q > 0 else 0
        # ---- sell
        stock = {(iid, b): plan[(iid, b)] for iid in items for b in (Batch.LUNCH, Batch.DINNER)}
        sold_w = dict.fromkeys(items, 0)
        sold_c = dict.fromkeys(items, 0)
        true_walk = dict.fromkeys(items, 0)
        conv_by_hour = {
            iid: dict(zip(PICKUP_HOURS, even_split(converted.get(iid, 0), 3), strict=True)) for iid in items
        }
        for slot in day_slots(d):
            for iid in items:
                walk = slot.share(demand[iid].get(slot.hour, 0))
                true_walk[iid] += walk
                conv = conv_by_hour[iid].get(slot.hour, 0) if slot.part in (0, 1) else 0
                sell = batch_for(slot, ref.hold_hours[ref.items[iid].category])
                if sell is None:
                    continue
                key = (iid, sell)
                w = min(walk, stock[key])
                stock[key] -= w
                c = min(conv, stock[key])
                stock[key] -= c
                sold_w[iid] += w
                sold_c[iid] += c
        for iid in items:
            setting = db.get(m.ItemSetting, (sess.session_id, iid))
            assert setting is not None
            revenue = (sold_w[iid] + sold_c[iid]) * setting.list_price_vnd
            out[iid] = BaselineItem(
                item_id=iid,
                cooked_lunch=plan[(iid, Batch.LUNCH)],
                cooked_dinner=plan[(iid, Batch.DINNER)],
                sold_walk_in=sold_w[iid],
                sold_converted_preorder=sold_c[iid],
                discarded=stock[(iid, Batch.LUNCH)] + stock[(iid, Batch.DINNER)],
                revenue_vnd=revenue,
                ingredient_cost_vnd=cost[iid],
                walk_in_lost=true_walk[iid] - sold_w[iid] + converted.get(iid, 0) - sold_c[iid],
            )
    return out


def store_baseline(db: Session, sess: m.DemoSession, results: Mapping[str, BaselineItem]) -> None:
    for iid in sorted(results):
        r = results[iid]
        row = db.get(m.BaselineResult, (sess.session_id, iid))
        if row is None:
            row = m.BaselineResult(session_id=sess.session_id, item_id=iid)
            db.add(row)
        row.cooked_lunch = r.cooked_lunch
        row.cooked_dinner = r.cooked_dinner
        row.sold_walk_in = r.sold_walk_in
        row.sold_converted_preorder = r.sold_converted_preorder
        row.discarded = r.discarded
        row.revenue_vnd = r.revenue_vnd
        row.ingredient_cost_vnd = r.ingredient_cost_vnd
    db.flush()


def total_true_walkins(db: Session, sess: m.DemoSession, ref: RefData) -> dict[str, int]:
    demand = walkin_demand(db, sess, ref)
    return {iid: sum(v for h, v in demand[iid].items() if 10 <= h <= 20) for iid in demand}
