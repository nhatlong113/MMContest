"""T4 — golden-hour release, exhaustive and exact (SYSTEM_DESIGN §7.9, BR-02, BR-04, BR-27).

For every option (k, ℓ), k = 0…R, ℓ ∈ Λ (one k = 0 option = "do not publish"):

  k = 0: full-price sales = min(R, W1 + W2), golden-hour sales = 0
  k > 0: full-price demand = W1 + (1 − θ(ℓ))·W2, golden-hour demand = G(ℓ) + θ(ℓ)·W2
         full-price sales = min(R − k, full-price demand), golden-hour sales = min(k, gh demand)
  waste = R − full-price sales − golden-hour sales
  value = mean_s [p·full + ℓ·gh − λ·waste]        (cooking cost is sunk and ignored)

Tie rule (transitive, order independent): among options with value ≥ V* − 1 VND take the smallest
k, then the highest price. Values are compared after rounding to 6 decimals so that the float
summation order can never flip a decision.
"""

from __future__ import annotations

import time

import numpy as np
import numpy.typing as npt

from app.ai._cpsat import EXHAUSTIVE_VERSION, make_meta
from app.ai.types import GhOption, GoldenHourIn, GoldenHourOut
from app.domain.core import round_half_up

FloatArray = npt.NDArray[np.float64]
TIE_TOLERANCE_VND = 1.0


def _validate(inp: GoldenHourIn) -> int:
    n_scen = len(inp.w1_scenarios)
    if n_scen == 0 or len(inp.w2_scenarios) != n_scen:
        raise ValueError("w1/w2 scenarios must be non-empty and of equal length")
    if inp.free_stock < 0 or inp.list_price_vnd <= 0 or inp.lambda_vnd < 0:
        raise ValueError("invalid free stock, list price or λ")
    if any(w < 0 for w in inp.w1_scenarios) or any(w < 0 for w in inp.w2_scenarios):
        raise ValueError("negative walk-in scenario")
    seen: set[int] = set()
    for level, price in inp.levels:
        if price <= 0 or price in seen:
            raise ValueError("Λ prices must be positive and distinct (BR-02)")
        seen.add(price)
        scen = inp.new_customer_scenarios.get(level)
        if scen is None or len(scen) != n_scen or any(g < 0 for g in scen):
            raise ValueError(f"new-customer scenarios missing or invalid for {level}")
        theta = inp.theta.get(level)
        if theta is None or not 0.0 <= theta <= 1.0:
            raise ValueError(f"θ missing or out of [0, 1] for {level}")
    return n_scen


def recommend_golden_hour(inp: GoldenHourIn) -> GoldenHourOut:
    start = time.perf_counter()
    _validate(inp)
    p = float(inp.list_price_vnd)
    lam = float(inp.lambda_vnd)
    r = inp.free_stock
    w1 = np.asarray(inp.w1_scenarios, dtype=np.float64)
    w2 = np.asarray(inp.w2_scenarios, dtype=np.float64)

    options: list[GhOption] = []
    # k = 0: no offer
    full0 = np.minimum(float(r), w1 + w2)
    waste0 = r - full0
    options.append(
        GhOption(
            k=0,
            price_level=None,
            price_vnd=None,
            exp_revenue_vnd=round_half_up(float((p * full0).mean())),
            exp_waste=round_half_up(float(waste0.mean())),
            exp_cannibalized=0,
            value=round(float((p * full0 - lam * waste0).mean()), 6),
        )
    )
    if r > 0:
        ks: FloatArray = np.arange(1, r + 1, dtype=np.float64)[:, None]  # (R, 1)
        for level, price in inp.levels:
            g = np.asarray(inp.new_customer_scenarios[level], dtype=np.float64)
            theta = float(inp.theta[level])
            full_demand = w1 + (1.0 - theta) * w2
            gh_demand = g + theta * w2
            full = np.minimum(r - ks, full_demand[None, :])  # (R, S)
            gh = np.minimum(ks, gh_demand[None, :])
            waste = r - full - gh
            revenue = p * full + price * gh
            value = (revenue - lam * waste).mean(axis=1)
            # switched customers are served after new ones (§7.9)
            cannib = np.minimum(theta * w2[None, :], np.maximum(0.0, ks - g[None, :])).mean(axis=1)
            rev_mean = revenue.mean(axis=1)
            waste_mean = waste.mean(axis=1)
            for idx in range(r):
                options.append(
                    GhOption(
                        k=idx + 1,
                        price_level=level,
                        price_vnd=price,
                        exp_revenue_vnd=round_half_up(float(rev_mean[idx])),
                        exp_waste=round_half_up(float(waste_mean[idx])),
                        exp_cannibalized=round_half_up(float(cannib[idx])),
                        value=round(float(value[idx]), 6),
                    )
                )

    recommended = _pick(options)
    rest = sorted(
        (o for o in options if o is not recommended),
        key=lambda o: (-o.value, o.k, -(o.price_vnd or 0)),
    )
    meta = make_meta("T4", start, model_version=EXHAUSTIVE_VERSION, solver_status="OPTIMAL")
    return GoldenHourOut(inp.item_id, recommended, (recommended, *rest), meta)


def _pick(options: list[GhOption]) -> GhOption:
    """Options with value ≥ V* − 1 VND → smallest k → highest price."""
    v_star = max(o.value for o in options)
    near = [o for o in options if o.value >= v_star - TIE_TOLERANCE_VND]
    return min(near, key=lambda o: (o.k, -(o.price_vnd or 0)))
