"""Golden-hour recommendations at 16:00 (UC-S09 step 3, UC-M07 re-run, UC-M08) — module T4.

Each (re)computation appends a recommendation with the next ``seq``; an older pending one becomes
``superseded`` so publishing it fails with STALE_RECOMMENDATION.
"""

from __future__ import annotations

from datetime import datetime, time

import numpy as np
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.ai.goldenhour import recommend_golden_hour
from app.ai.types import GhOption, GoldenHourIn
from app.db import models as m
from app.domain.core import (
    GH_START,
    GH_THETA,
    LAMBDA_WASTE_FACTOR,
    SELLING_HOURS,
    at,
    gh_window_end,
    price_levels,
)
from app.domain.enums import ForecastTarget, PickedUpBy, RecDecision
from app.services import cookplan_service, forecast_service
from app.services import goldenhour_service as gh
from app.services.refdata import RefData
from app.services.session_service import log_ai

MAX_ALTERNATIVES = 3


def _round_share(w: np.ndarray, share: float) -> tuple[int, ...]:
    return tuple(int(x) for x in np.floor(np.round(w * share, 9) + 0.5).astype(np.int64))


def _option_dict(o: GhOption) -> dict[str, object]:
    return {
        "k": o.k,
        "price_level": o.price_level.value if o.price_level is not None else None,
        "price_vnd": o.price_vnd,
        "exp_revenue_vnd": o.exp_revenue_vnd,
        "exp_waste": o.exp_waste,
        "exp_cannibalized": o.exp_cannibalized,
    }


def _shown_options(options: tuple[GhOption, ...]) -> list[GhOption]:
    """Recommended first, up to 3 alternatives with k > 0, and the "do not open" option."""
    best = options[0]
    shown = [best]
    for o in options[1:]:
        if len(shown) > MAX_ALTERNATIVES:
            break
        if o.k > 0 and all((o.k, o.price_level) != (s.k, s.price_level) for s in shown):
            shown.append(o)
    if all(s.k != 0 for s in shown):
        shown.append(next(o for o in options if o.k == 0))
    return shown


def recommend_item(
    db: Session, sess: m.DemoSession, ref: RefData, item_id: str
) -> m.GoldenHourRecommendation | None:
    """Run T4 for one eligible item without an active offer; None if not eligible."""
    sid, d = sess.session_id, sess.service_date
    setting = db.get(m.ItemSetting, (sid, item_id))
    assert setting is not None
    item = ref.items[item_id]
    if not cookplan_service.item_eligible(ref, setting) or gh.active_offer(db, sid, item_id, d) is not None:
        return None
    plan = db.get(m.CookPlan, (sid, item.merchant_id, item_id, d))
    kappa = plan.kappa_vnd if plan is not None else cookplan_service.kappa(db, sess, ref, item_id)
    r = gh.gh_capacity(db, sid, item.merchant_id, item_id, d)
    q = forecast_service.quantiles_of(forecast_service.stored(db, sess, ForecastTarget.WALK_IN)[item_id])
    w = forecast_service.walk_scenarios(sess, item_id, q)
    end = gh_window_end(d, ref.hold_hours[item.category])
    window = [h for h in SELLING_HOURS if at(d, GH_START) <= at(d, time(h, 0)) < end]
    rho1 = ref.share(item.category, [16, 17])
    rho2 = ref.share(item.category, window)
    levels = tuple(price_levels(setting.list_price_vnd, setting.floor_price_vnd))
    inp = GoldenHourIn(
        item_id=item_id,
        list_price_vnd=setting.list_price_vnd,
        free_stock=r,
        levels=levels,
        lambda_vnd=LAMBDA_WASTE_FACTOR * kappa,
        w1_scenarios=_round_share(w, rho1),
        w2_scenarios=_round_share(w, rho2),
        new_customer_scenarios={
            lv: tuple(int(x) for x in cookplan_service.gh_demand_scenarios(sess, ref, item_id, lv))
            for lv, _ in levels
        },
        theta={lv: GH_THETA[lv] for lv, _ in levels},
    )
    out = recommend_golden_hour(inp)
    shown = _shown_options(out.options)
    run_id = log_ai(
        db,
        sid,
        out.meta,
        {"item_id": item_id, "free_stock": r, "kappa": kappa, "levels": [[lv.value, p] for lv, p in levels]},
        {"recommended": _option_dict(out.recommended), "options": [_option_dict(o) for o in shown]},
    )
    prev = gh.latest_rec(db, sid, item_id, d)
    if prev is not None and prev.decision == RecDecision.PENDING.value:
        prev.decision = RecDecision.SUPERSEDED.value
    seq = int(
        db.scalar(
            select(func.coalesce(func.max(m.GoldenHourRecommendation.seq), 0)).where(
                m.GoldenHourRecommendation.session_id == sid,
                m.GoldenHourRecommendation.item_id == item_id,
                m.GoldenHourRecommendation.service_date == d,
            )
        )
        or 0
    )
    rec = m.GoldenHourRecommendation(
        session_id=sid,
        seq=seq + 1,
        item_id=item_id,
        service_date=d,
        free_stock=r,
        recommended_k=out.recommended.k,
        recommended_price_level=out.recommended.price_level.value if out.recommended.price_level else None,
        recommended_price_vnd=out.recommended.price_vnd,
        options=[_option_dict(o) for o in shown],
        decision=RecDecision.PENDING.value,
        ai_run_id=run_id,
    )
    db.add(rec)
    db.flush()
    return rec


def accept(
    db: Session,
    sess: m.DemoSession,
    ref: RefData,
    rec: m.GoldenHourRecommendation,
    by: PickedUpBy,
    now: datetime,
) -> None:
    """Publish the recommended option (k > 0) or decline it (k = 0) — §2.2 rule 4."""
    if rec.recommended_k > 0 and rec.recommended_price_vnd is not None:
        gh.publish(
            db,
            sess,
            ref,
            rec_id=rec.rec_id,
            qty_total=rec.recommended_k,
            price_vnd=rec.recommended_price_vnd,
            safety_attested=True,
            published_by=by,
            now=now,
        )
    else:
        gh.decline(db, sess, rec.rec_id)


def recommend_all_on_p6(db: Session, sess: m.DemoSession, ref: RefData, now: datetime) -> None:
    """UC-S09 (3): T4 for every eligible item; simulated merchants publish as recommended."""
    for iid in sorted(ref.items):
        rec = recommend_item(db, sess, ref, iid)
        if rec is not None and ref.items[iid].merchant_id != sess.judge_merchant_id:
            accept(db, sess, ref, rec, PickedUpBy.AUTO_AGENT, now)


def pending_for_judge(db: Session, sess: m.DemoSession, ref: RefData) -> list[m.GoldenHourRecommendation]:
    out = []
    for iid in sorted(ref.items_by_merchant[sess.judge_merchant_id]):
        if gh.active_offer(db, sess.session_id, iid, sess.service_date) is not None:
            continue
        rec = gh.latest_rec(db, sess.session_id, iid, sess.service_date)
        if rec is not None and rec.decision == RecDecision.PENDING.value:
            out.append(rec)
    return out


def judge_decided(db: Session, sess: m.DemoSession, ref: RefData) -> bool:
    """§2.2 rule 4 (P6): every eligible item has an active offer or a non-pending latest decision."""
    return not pending_for_judge(db, sess, ref)
