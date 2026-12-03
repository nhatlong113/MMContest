"""Market simulator (§2.2 rules 2 and 5, §10.3, §10.4, §10.5b).

Time is processed in *slots*: one-hour buckets 10:00–21:00, with hour 13 split at 13:30 so that
no-show portions returned at 13:30 are only sold to customers of 13:30–14:00 onwards.

Inside one slot, in this order:
  (a) agent pre-order pickups whose deterministic pickup time falls in the slot;
  (b) walk-in customers buy at list price from the batch sellable at that time
      (lunch batch before 16:00, dinner batch from 16:00), losing the sale on a stock-out;
      during an open golden-hour offer, channel switchers are removed from the walk-ins first;
  (c) golden-hour agents: new customers first, then switchers (who leave if sold out).
      Agents always pick up within the same step.
Expiry of judge holds is done by the clock service after the slot (rule 5 iv).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import models as m
from app.domain.core import (
    DINNER_BATCH_TIME,
    GH_CONV,
    GH_THETA,
    PICKUP_END,
    PICKUP_START,
    SELLING_HOURS,
    at,
    gh_window_end,
    lunch_batch_expiry,
    rng_for,
)
from app.domain.enums import Batch, OfferStatus, PickedUpBy, PortionEventType, PreorderStatus, PriceLevel
from app.services import goldenhour_service as gh
from app.services import ledger, preorder_service
from app.services.refdata import RefData
from app.sim.truth import even_split, hourly_walkin_demand, split_half_hour


@dataclass(frozen=True)
class Slot:
    hour: int
    start: datetime
    end: datetime
    part: int  # 0 = whole hour, 1/2 = first/second half of hour 13

    def share(self, hourly: int) -> int:
        if self.part == 0:
            return hourly
        first, second = split_half_hour(hourly)
        return first if self.part == 1 else second


def day_slots(d: date) -> list[Slot]:
    out: list[Slot] = []
    for h in SELLING_HOURS:
        start = at(d, time(h, 0))
        if h == 13:
            mid = at(d, time(13, 30))
            out += [Slot(13, start, mid, 1), Slot(13, mid, start + timedelta(hours=1), 2)]
        else:
            out.append(Slot(h, start, start + timedelta(hours=1), 0))
    return out


def slots_between(d: date, start: datetime, end: datetime) -> list[Slot]:
    """Slots fully inside [start, end). Clock points and 13:30 are always slot boundaries."""
    return [s for s in day_slots(d) if start <= s.start and s.end <= end]


@dataclass(frozen=True)
class SimParams:
    """Simulator 'truth' for golden-hour behaviour: assumptions × U(0.7, 1.3) per session (§10.5b)."""

    conv: dict[PriceLevel, float]
    theta: dict[PriceLevel, float]
    beta: dict[str, float]

    @staticmethod
    def for_session(seed: int, ref: RefData) -> SimParams:
        def factor(*keys: object) -> float:
            return float(rng_for(seed, "perturb", *keys).uniform(0.7, 1.3))

        return SimParams(
            conv={lv: min(1.0, c * factor("conv", lv.value)) for lv, c in GH_CONV.items()},
            theta={lv: min(1.0, t * factor("theta", lv.value)) for lv, t in GH_THETA.items()},
            beta={iid: b * factor("beta", iid) for iid, b in sorted(ref.gh_beta.items())},
        )


def batch_for(slot: Slot, hold_hours: int) -> Batch | None:
    """Batch sellable during the whole slot (food-safety hold policy, §2.1)."""
    d = slot.start.date()
    if slot.start < at(d, DINNER_BATCH_TIME):
        return Batch.LUNCH if slot.end <= lunch_batch_expiry(d, hold_hours) else None
    return Batch.DINNER if slot.end <= gh_window_end(d, hold_hours) else None


def pickup_time(sess: m.DemoSession, p: m.Preorder, p_pickup: float) -> datetime | None:
    """Deterministic agent pickup instant in [11:00, 13:30), or None for a no-show (§10.4)."""
    g = rng_for(sess.seed, "agent_pickup", p.buyer_id, p.item_id, p.service_date.isoformat())
    if g.random() >= p_pickup:
        return None
    start = at(p.service_date, PICKUP_START)
    seconds = int((at(p.service_date, PICKUP_END) - start).total_seconds())
    return start + timedelta(seconds=int(g.integers(0, seconds)))


def _agent_pickups(
    db: Session, sess: m.DemoSession, ref: RefData, d: date
) -> list[tuple[datetime, m.Preorder]]:
    rows = db.scalars(
        select(m.Preorder)
        .where(
            m.Preorder.session_id == sess.session_id,
            m.Preorder.service_date == d,
            m.Preorder.status == PreorderStatus.LOCKED.value,
            m.Preorder.buyer_id != sess.judge_buyer_id,
        )
        .order_by(m.Preorder.item_id, m.Preorder.buyer_id)
    )
    out = [(due, p) for p in rows if (due := pickup_time(sess, p, ref.p_pickup_mean)) is not None]
    out.sort(key=lambda x: (x[0], x[1].item_id, x[1].buyer_id))
    return out


def walkin_demand(db: Session, sess: m.DemoSession, ref: RefData) -> dict[str, dict[int, int]]:
    out: dict[str, dict[int, int]] = {}
    data_dir = get_settings().data_dir
    for iid in sorted(ref.items):
        setting = db.get(m.ItemSetting, (sess.session_id, iid))
        assert setting is not None
        item = ref.items[iid]
        out[iid] = hourly_walkin_demand(
            data_dir,
            seed=sess.seed,
            item_id=iid,
            d=sess.service_date,
            shares=ref.hourly[item.category],
            list_price=setting.list_price_vnd,
            p_ref=item.default_list_price_vnd,
        )
    return out


def window_hours(offer: m.GoldenHourOffer) -> list[int]:
    d = offer.service_date
    return [h for h in SELLING_HOURS if offer.window_start <= at(d, time(h, 0)) < offer.window_end]


def new_gh_customers(sess: m.DemoSession, params: SimParams, offer: m.GoldenHourOffer, hour: int) -> int:
    """New golden-hour customers of the offer's level, split evenly over the window hours."""
    hours = window_hours(offer)
    if hour not in hours:
        return 0
    level = PriceLevel(offer.price_level)
    mean = params.beta.get(offer.item_id, 0.0) * params.conv[level]
    total = int(rng_for(sess.seed, "gh_new", offer.item_id, level.value).poisson(mean))
    return even_split(total, len(hours))[hours.index(hour)]


def switchers(sess: m.DemoSession, params: SimParams, offer: m.GoldenHourOffer, hour: int, walk: int) -> int:
    level = PriceLevel(offer.price_level)
    g = rng_for(sess.seed, "gh_switch", offer.item_id, level.value, hour)
    return int(g.binomial(walk, params.theta[level]))


def _next_agent_no(db: Session, sid: object, item_id: str) -> int:
    prefix = f"gh_{item_id}_"
    n = db.scalar(
        select(func.count())
        .select_from(m.ReservationGroup)
        .where(m.ReservationGroup.session_id == sid, m.ReservationGroup.buyer_id.like(f"{prefix}%"))
    )
    return int(n or 0) + 1


def agent_gh_buy(
    db: Session, sess: m.DemoSession, offer: m.GoldenHourOffer, n: int, now: datetime, *, is_switch: bool
) -> int:
    """n agents each reserve one portion and pick up immediately; stops when sold out."""
    bought = 0
    no = _next_agent_no(db, sess.session_id, offer.item_id)
    for _ in range(n):
        if offer.status != OfferStatus.PUBLISHED.value or offer.qty_remaining < 1:
            break
        buyer = f"gh_{offer.item_id}_{no}"
        group = gh.reserve(
            db,
            sess,
            buyer_id=buyer,
            lines=[(offer.offer_id, 1, None)],
            idempotency_key=f"agent:{buyer}",
            now=now,
            is_channel_switch=is_switch,
            enforce_hold_limit=False,  # fresh anonymous buyer each time
        )
        gh.pick_up_group(db, sess, group, now, PickedUpBy.AUTO_AGENT)
        bought += 1
        no += 1
    return bought


@dataclass
class SimStats:
    walk_in_sold: int = 0
    walk_in_lost: int = 0
    preorder_picked: int = 0
    gh_agent_sold: int = 0


def simulate(db: Session, sess: m.DemoSession, ref: RefData, start: datetime, end: datetime) -> SimStats:
    """Simulate every slot fully inside [start, end) of the service date."""
    d = sess.service_date
    slots = slots_between(d, start, end)
    stats = SimStats()
    if not slots:
        return stats
    demand = walkin_demand(db, sess, ref)
    params = SimParams.for_session(sess.seed, ref)
    pickups = _agent_pickups(db, sess, ref, d)
    for slot in slots:
        for due, p in pickups:
            if slot.start <= due < slot.end and p.status == PreorderStatus.LOCKED.value:
                preorder_service.pick_up_preorder(db, sess, p, due, PickedUpBy.AUTO_AGENT)
                stats.preorder_picked += 1
        for iid in sorted(ref.items):
            it = ref.items[iid]
            walk = slot.share(demand[iid].get(slot.hour, 0))
            offer = gh.active_offer(db, sess.session_id, iid, d)
            in_window = offer is not None and offer.window_start <= slot.start < offer.window_end
            n_switch = (
                switchers(sess, params, offer, slot.hour, walk) if offer is not None and in_window else 0
            )
            full_price = walk - n_switch
            batch = batch_for(slot, ref.hold_hours[it.category])
            sold = 0
            if batch is not None and full_price > 0:
                sold = min(full_price, ledger.free_stock(db, sess.session_id, iid, d, batch))
                ledger.add_event(
                    db,
                    sess.session_id,
                    merchant_id=it.merchant_id,
                    item_id=iid,
                    d=d,
                    etype=PortionEventType.WALK_IN_SALE,
                    batch=batch,
                    qty=sold,
                    sim_at=slot.start,
                )
            stats.walk_in_sold += sold
            stats.walk_in_lost += full_price - sold
            if offer is not None and in_window:
                new = new_gh_customers(sess, params, offer, slot.hour)
                got_new = agent_gh_buy(db, sess, offer, new, slot.start, is_switch=False)
                got_switch = agent_gh_buy(db, sess, offer, n_switch, slot.start, is_switch=True)
                stats.gh_agent_sold += got_new + got_switch
                stats.walk_in_lost += n_switch - got_switch  # switchers facing a sold-out offer leave
    db.flush()
    return stats
