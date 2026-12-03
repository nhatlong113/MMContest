"""T1 — ingredient needs of one merchant for service day T (SYSTEM_DESIGN.md §7.6).

For every scenario s and ingredient j::

    Need_j^s    = Σᵢ BOMᵢⱼ × (Lᵢ + Wᵢ^s + Dᵢ^s)
    need_min_j  = max(0, Σᵢ BOMᵢⱼ × Lᵢ − Inv_j(T))
    need_rec_j  = max(need_min_j, Quantile_α(Need_j^s) − Inv_j(T))

``Lᵢ`` = locked pre-orders, ``Wᵢ^s`` / ``Dᵢ^s`` = walk-in (D1 → SG) and same-day (D2 → SG) scenarios,
``Inv_j(T)`` = usable lots at T (BR-16). The α-quantile is taken over the **per-ingredient total** of
each scenario — not the sum of per-item quantiles. ``Quantile_α`` is the inverted CDF (§7.10).
"""

from __future__ import annotations

import time
from collections.abc import Mapping, Sequence
from typing import NamedTuple

import numpy as np
from numpy.typing import NDArray

from app.ai.scenarios import quantile_inverted_cdf
from app.ai.types import RunMeta
from app.domain.core import round_half_up

SERVICE_LEVELS: tuple[float, ...] = (0.5, 0.75, 0.9)  # α offered to merchants (§0.3)
DEFAULT_SERVICE_LEVEL = 0.75
T1_VERSION = "t1-quantile-of-sum-v1"

ScenarioInput = Sequence[int] | NDArray[np.int64]


class IngredientNeed(NamedTuple):
    need_min: int  # covers the locked pre-orders only (BR-13 lower bound)
    need_recommended: int  # α-quantile of the scenario total, net of usable inventory


def _scenario_array(name: str, item_id: str, values: ScenarioInput) -> NDArray[np.int64]:
    arr = np.asarray(values)
    if arr.ndim != 1 or arr.size == 0:
        raise ValueError(f"{name} scenarios of item {item_id} must be a non-empty 1-D sequence")
    if not np.issubdtype(arr.dtype, np.integer):
        raise TypeError(f"{name} scenarios of item {item_id} must be integers")
    if (arr < 0).any():
        raise ValueError(f"{name} scenarios of item {item_id} must be >= 0")
    return arr.astype(np.int64)


def ingredient_needs(
    locked: Mapping[str, int],
    walk_scenarios: Mapping[str, ScenarioInput],
    same_day_scenarios: Mapping[str, ScenarioInput],
    bom: Mapping[str, Mapping[str, int]],
    inventory: Mapping[str, int],
    alpha: float = DEFAULT_SERVICE_LEVEL,
) -> dict[str, IngredientNeed]:
    """T1 for one merchant.

    Args:
        locked: item_id → Lᵢ (missing item = 0).
        walk_scenarios: item_id → Wᵢ^s, s = 1…S (required for every item of ``bom``).
        same_day_scenarios: item_id → Dᵢ^s, same S (required for every item of ``bom``).
        bom: item_id → {ingredient_id → base units per portion}; defines the merchant's items.
        inventory: ingredient_id → usable base units at T (missing = 0).
        alpha: service level α ∈ (0, 1].

    Returns:
        ingredient_id → (need_min, need_recommended) for every ingredient used by ``bom``,
        ordered by ingredient_id.
    """
    if not 0.0 < alpha <= 1.0:
        raise ValueError(f"alpha must be in (0, 1], got {alpha}")
    items = set(bom)
    for name, mapping in (("locked", locked), ("walk-in", walk_scenarios), ("same-day", same_day_scenarios)):
        unknown = sorted(set(mapping) - items)
        if unknown:
            raise ValueError(f"{name} input has items without a BOM: {unknown}")
    for ing, qty in inventory.items():
        if qty < 0:
            raise ValueError(f"inventory of {ing} must be >= 0")

    n_scenarios: int | None = None
    locked_total: dict[str, int] = {}
    scenario_total: dict[str, NDArray[np.int64]] = {}
    for item_id in sorted(bom):
        l_i = int(locked.get(item_id, 0))
        if l_i < 0:
            raise ValueError(f"locked pre-orders of {item_id} must be >= 0")
        if item_id not in walk_scenarios or item_id not in same_day_scenarios:
            raise ValueError(f"item {item_id} needs both walk-in and same-day scenarios")
        w = _scenario_array("walk-in", item_id, walk_scenarios[item_id])
        d = _scenario_array("same-day", item_id, same_day_scenarios[item_id])
        if n_scenarios is None:
            n_scenarios = int(w.size)
        if w.size != n_scenarios or d.size != n_scenarios:
            raise ValueError("every item must have the same number of walk-in and same-day scenarios")
        portions = l_i + w + d  # Lᵢ + Wᵢ^s + Dᵢ^s
        for ing, per_portion in bom[item_id].items():
            if per_portion <= 0:
                raise ValueError(f"BOM quantity of {item_id}/{ing} must be > 0")
            locked_total[ing] = locked_total.get(ing, 0) + per_portion * l_i
            prev = scenario_total.get(ing)
            scenario_total[ing] = per_portion * portions if prev is None else prev + per_portion * portions

    out: dict[str, IngredientNeed] = {}
    for ing in sorted(scenario_total):
        inv = int(inventory.get(ing, 0))
        need_min = max(0, locked_total[ing] - inv)
        need_rec = max(need_min, quantile_inverted_cdf(scenario_total[ing], alpha) - inv)
        out[ing] = IngredientNeed(need_min=need_min, need_recommended=need_rec)
    return out


def ingredient_needs_with_meta(
    locked: Mapping[str, int],
    walk_scenarios: Mapping[str, ScenarioInput],
    same_day_scenarios: Mapping[str, ScenarioInput],
    bom: Mapping[str, Mapping[str, int]],
    inventory: Mapping[str, int],
    alpha: float = DEFAULT_SERVICE_LEVEL,
) -> tuple[dict[str, IngredientNeed], RunMeta]:
    """:func:`ingredient_needs` plus the ``RunMeta`` the calling service writes to ``ai_runs``."""
    started = time.perf_counter()
    needs = ingredient_needs(locked, walk_scenarios, same_day_scenarios, bom, inventory, alpha)
    meta = RunMeta(
        module="T1",
        model_version=T1_VERSION,
        status="ok",
        latency_ms=round_half_up((time.perf_counter() - started) * 1000.0),
        notes=(f"alpha={alpha}",),
    )
    return needs, meta
