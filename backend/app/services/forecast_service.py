"""D1/D2 forecasts of day T (UC-S01b) and the scenario streams built from them (SG, §7.5).

Forecasts run once, when entering P1 (T−1 19:00), on data ≤ T−2 (INV-10). Scenario streams are
keyed by business keys (session seed, item, quantity name) so the same seed always yields the same
scenarios (INV-12).
"""

from __future__ import annotations

from dataclasses import asdict
from functools import lru_cache
from pathlib import Path

import numpy as np
from numpy.typing import NDArray
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.forecast import ForecastResult, History, forecast_same_day, get_forecast_model
from app.ai.scenarios import poisson_samples, sample_from_quantiles
from app.ai.types import Quantiles
from app.db import models as m
from app.domain.core import SCENARIOS, round_half_up
from app.domain.enums import ForecastTarget
from app.services import preorder_service
from app.services.refdata import RefData
from app.services.session_service import log_ai

IntArray = NDArray[np.int64]


@lru_cache(maxsize=2)
def history_for(data_dir: str) -> History:
    """Observed sales history (reference data, read-only) — loaded once per process."""
    return History.from_json_dir(Path(data_dir))


def _row(sess: m.DemoSession, r: ForecastResult) -> m.Forecast:
    q = r.quantiles
    return m.Forecast(
        session_id=sess.session_id,
        item_id=r.item_id,
        target_date=r.target_date,
        target=r.target.value,
        p10=q.p10,
        p50=q.p50,
        p75=q.p75,
        p90=q.p90,
        data_until_date=r.data_until_date,
        method=r.method.value,
        model_version=r.model_version,
    )


def run_forecasts(
    db: Session, sess: m.DemoSession, ref: RefData, *, data_dir: Path, models_dir: Path
) -> tuple[dict[str, ForecastResult], dict[str, ForecastResult]]:
    """D1 (walk-in) and D2 (same-day pre-orders) for every item of day T; rows + ai_runs written."""
    history = history_for(str(data_dir))
    model = get_forecast_model(models_dir)
    items = sorted(ref.items)
    locked: dict[str, int] = {}
    for mid in sorted(ref.merchants):
        locked.update(preorder_service.locked_by_item(db, sess.session_id, mid, sess.service_date))
    prices = {}
    for iid in items:
        s = db.get(m.ItemSetting, (sess.session_id, iid))
        assert s is not None
        prices[iid] = s.list_price_vnd
    walk, meta1 = model.forecast_walk_in(
        history, items, sess.service_date, preorder_locked=locked, list_prices=prices
    )
    same, meta2 = forecast_same_day(history, items, sess.service_date)
    for res in (walk, same):
        for iid in items:
            db.add(_row(sess, res[iid]))
    db.flush()
    log_ai(
        db,
        sess.session_id,
        meta1,
        {"target_date": sess.service_date.isoformat(), "preorder_locked": locked, "list_prices": prices},
        {iid: {**asdict(walk[iid].quantiles), "method": walk[iid].method.value} for iid in items},
    )
    log_ai(
        db,
        sess.session_id,
        meta2,
        {"target_date": sess.service_date.isoformat()},
        {iid: {**asdict(same[iid].quantiles), "nu": same[iid].mean} for iid in items},
    )
    return walk, same


def stored(db: Session, sess: m.DemoSession, target: ForecastTarget) -> dict[str, m.Forecast]:
    rows = db.scalars(
        select(m.Forecast).where(
            m.Forecast.session_id == sess.session_id,
            m.Forecast.target_date == sess.service_date,
            m.Forecast.target == target.value,
        )
    )
    return {r.item_id: r for r in rows}


def quantiles_of(row: m.Forecast) -> Quantiles:
    return Quantiles(row.p10, row.p50, row.p75, row.p90)


def walk_scenarios(sess: m.DemoSession, item_id: str, q: Quantiles) -> IntArray:
    """W^s of day T (whole day) — identical stream for T1, T3 and T4."""
    return sample_from_quantiles(q, (sess.seed, "walk_in", item_id, sess.service_date.isoformat()), SCENARIOS)


def same_day_scenarios(sess: m.DemoSession, item_id: str, nu: float) -> IntArray:
    return poisson_samples(nu, (sess.seed, "same_day", item_id, sess.service_date.isoformat()), SCENARIOS)


def split_batches(w: IntArray, rho_lunch: float) -> tuple[IntArray, IntArray]:
    """§7.7: W_L = round(ρ_L·W) (half-up), W_D = W − W_L."""
    lunch = np.floor(np.round(w * rho_lunch, 9) + 0.5).astype(np.int64)
    return lunch, w - lunch


def batch_caps(q: Quantiles, rho_lunch: float) -> tuple[int, int]:
    """P90(W_L) = round(ρ_L·p90) (half-up), P90(W_D) = p90 − P90(W_L)."""
    lunch = round_half_up(round(q.p90 * rho_lunch, 9))
    return lunch, q.p90 - lunch


def same_day_nu(sess: m.DemoSession, ref: RefData, data_dir: Path) -> dict[str, float]:
    """ν of D2 per item (deterministic, cheap — recomputed instead of stored)."""
    res, _ = forecast_same_day(history_for(str(data_dir)), sorted(ref.items), sess.service_date)
    return {iid: float(r.mean or 0.0) for iid, r in res.items()}
