"""T3 two-batch cook plan (SYSTEM_DESIGN §7.7, BR-06, INV-07, INV-12, §16.1 fallback)."""

from __future__ import annotations

import itertools
from fractions import Fraction

import numpy as np
import pytest

from app.ai.cookplan import solve_cook_plan
from app.ai.types import CookItemIn, CookPlanIn, CookPlanOut


def item(
    item_id: str,
    *,
    p: int = 40000,
    sigma: int = 20000,
    gbar: int = 28000,
    p_pre: int = 36000,
    kappa: int = 20000,
    locked: int = 0,
    lunch_cap: int = 5,
    dinner_cap: int = 5,
    wl: tuple[int, ...] = (0,),
    wd: tuple[int, ...] = (0,),
    gh: tuple[int, ...] | None = None,
    bom: dict[str, int] | None = None,
) -> CookItemIn:
    return CookItemIn(
        item_id=item_id,
        list_price_vnd=p,
        gh_value_vnd=sigma,
        gh_price_vnd=gbar,
        preorder_price_vnd=p_pre,
        kappa_vnd=kappa,
        locked_preorders=locked,
        lunch_cap=lunch_cap,
        dinner_cap=dinner_cap,
        walk_lunch_scenarios=wl,
        walk_dinner_scenarios=wd,
        gh_scenarios=gh if gh is not None else (0,) * len(wl),
        bom=bom or {},
    )


def worked_instance() -> CookPlanIn:
    """Design-review example (scratchpad t3.py), single batch: mapped onto two batches with an
    empty lunch batch (W_L = 0, lunch cap 0), so c_D carries all walk-in demand of the day."""
    i1 = item(
        "I0101", p=40000, sigma=26634, gbar=28000, p_pre=36000, kappa=26634, locked=10,
        lunch_cap=0, dinner_cap=27, wl=(0,) * 5, wd=(12, 8, 17, 35, 4), gh=(3, 3, 1, 0, 3),
        bom={"G01": 150, "G02": 200},
    )  # fmt: skip
    i2 = item(
        "I0102", p=30000, sigma=10954, gbar=21000, p_pre=27000, kappa=10954, locked=5,
        lunch_cap=0, dinner_cap=15, wl=(0,) * 5, wd=(8, 13, 7, 14, 8), gh=(0, 2, 2, 3, 4),
        bom={"G03": 2, "G02": 200},
    )  # fmt: skip
    return CookPlanIn((i1, i2), {"G01": 3900, "G02": 8500, "G03": 36}, 60, 42)


def random_instance(seed: int, n_items: int = 3, n_scen: int = 30) -> CookPlanIn:
    rng = np.random.default_rng(seed)
    items = []
    for k in range(n_items):
        p = int(rng.integers(20, 60)) * 1000
        kappa = int(p * rng.uniform(0.3, 0.7))
        gbar = (int(p * 0.7) // 1000) * 1000
        eligible = rng.random() < 0.7
        p90 = int(rng.integers(4, 20))
        lunch_cap = round(0.6 * p90)
        items.append(
            item(
                f"I{k:02d}",
                p=p,
                sigma=min(gbar, kappa) if eligible else 0,
                gbar=gbar if eligible else 0,
                p_pre=(int(p * 0.9) // 1000) * 1000,
                kappa=kappa,
                locked=int(rng.integers(0, 6)),
                lunch_cap=lunch_cap,
                dinner_cap=p90 - lunch_cap,
                wl=tuple(int(x) for x in rng.poisson(0.5 * p90, n_scen)),
                wd=tuple(int(x) for x in rng.poisson(0.4 * p90, n_scen)),
                gh=tuple(int(x) for x in rng.poisson(2, n_scen)) if eligible else (0,) * n_scen,
                bom={"G01": int(rng.integers(50, 200)), "G02": int(rng.integers(0, 3))},
            )
        )
    locked_g01 = sum(it.bom["G01"] * it.locked_preorders for it in items)
    inventory = {"G01": locked_g01 + int(rng.integers(0, 4000)), "G02": int(rng.integers(10, 60))}
    inventory["G02"] = max(inventory["G02"], sum(it.bom["G02"] * it.locked_preorders for it in items))
    capacity = sum(it.locked_preorders for it in items) + int(rng.integers(0, 40))
    return CookPlanIn(tuple(items), inventory, capacity, seed)


def check_feasible(inp: CookPlanIn, out: CookPlanOut) -> None:
    by_id = {it.item_id: it for it in inp.items}
    used: dict[str, int] = {}
    total = 0
    for o in out.items:
        it = by_id[o.item_id]
        assert it.locked_preorders <= o.lunch_qty <= it.locked_preorders + it.lunch_cap  # BR-06
        assert 0 <= o.dinner_qty <= it.dinner_cap  # BR-06
        total += o.lunch_qty + o.dinner_qty
        for j, q in it.bom.items():
            used[j] = used.get(j, 0) + q * (o.lunch_qty + o.dinner_qty)
    assert total <= inp.capacity
    for j, q in used.items():
        assert q <= inp.inventory.get(j, 0)


def exact_objective(it: CookItemIn, c_l: int, c_d: int) -> Fraction:
    """§7.7 objective of one item, written directly from the formula with exact fractions."""
    n = len(it.walk_lunch_scenarios)
    sigma = min(it.gh_value_vnd, it.kappa_vnd)
    lam = Fraction(it.kappa_vnd, 2)
    acc = Fraction(0)
    for s in range(n):
        x_l = min(c_l - it.locked_preorders, it.walk_lunch_scenarios[s])
        w_l = c_l - it.locked_preorders - x_l
        x_d = min(c_d, it.walk_dinner_scenarios[s])
        v = min(c_d - x_d, it.gh_scenarios[s])
        w_d = c_d - x_d - v
        acc += it.list_price_vnd * (x_l + x_d) + sigma * v - lam * (w_l + w_d)
    return acc / n - it.kappa_vnd * (c_l + c_d)


# ----------------------------------------------------------------------------- regression
def test_t3_worked_example_c_21_and_17() -> None:
    out = solve_cook_plan(worked_instance())
    got = {o.item_id: o for o in out.items}
    assert got["I0101"].lunch_qty + got["I0101"].dinner_qty == 21
    assert got["I0102"].lunch_qty + got["I0102"].dinner_qty == 17
    assert (got["I0101"].lunch_qty, got["I0102"].lunch_qty) == (10, 5)  # = L (empty lunch batch)
    # money-valued expected profit p_pre·L + E[p·x + ḡ·v] − κ·c
    assert got["I0101"].expected_profit_vnd == 194286
    assert got["I0102"].expected_profit_vnd == 255982
    assert (got["I0101"].expected_walk_sales, got["I0101"].expected_gh_sales) == (9, 1)  # 9.0, 1.2
    assert got["I0102"].expected_waste == 1  # 1.4
    assert out.meta.solver_status == "OPTIMAL" and not out.meta.fallback_used


# ----------------------------------------------------------------------------- BR-06 / resources
@pytest.mark.parametrize("seed", range(10))
def test_br06_batch_caps_and_cl_at_least_locked(seed: int) -> None:
    inp = random_instance(seed)
    out = solve_cook_plan(inp)
    assert out.meta.status == "ok"
    check_feasible(inp, out)


def test_t3_ingredient_limit_binds() -> None:
    it = item("A", locked=2, lunch_cap=10, dinner_cap=10, wl=(10,), wd=(10,), bom={"G01": 100})
    out = solve_cook_plan(CookPlanIn((it,), {"G01": 700}, 100, 1))
    o = out.items[0]
    assert o.lunch_qty + o.dinner_qty == 7  # 700 g / 100 g per portion
    assert o.lunch_qty >= 2


def test_t3_capacity_limit_binds() -> None:
    a = item("A", locked=1, lunch_cap=8, dinner_cap=8, wl=(8,), wd=(8,))
    b = item("B", locked=1, lunch_cap=8, dinner_cap=8, wl=(8,), wd=(8,))
    inp = CookPlanIn((a, b), {}, 10, 1)
    out = solve_cook_plan(inp)
    check_feasible(inp, out)
    assert sum(o.lunch_qty + o.dinner_qty for o in out.items) == 10


@pytest.mark.parametrize("seed", range(6))
def test_t3_matches_brute_force_optimum_then_min_total(seed: int) -> None:
    inp = random_instance(seed + 100, n_items=2, n_scen=12)
    out = solve_cook_plan(inp)
    items = sorted(inp.items, key=lambda it: it.item_id)
    best: tuple[Fraction, int] | None = None
    ranges = [
        (range(it.locked_preorders, it.locked_preorders + it.lunch_cap + 1), range(it.dinner_cap + 1))
        for it in items
    ]
    for plan in itertools.product(*[itertools.product(rl, rd) for rl, rd in ranges]):
        total = sum(c_l + c_d for c_l, c_d in plan)
        if total > inp.capacity:
            continue
        if any(
            sum(it.bom.get(j, 0) * (c_l + c_d) for it, (c_l, c_d) in zip(items, plan, strict=True)) > inv
            for j, inv in inp.inventory.items()
        ):
            continue
        obj = sum(exact_objective(it, c_l, c_d) for it, (c_l, c_d) in zip(items, plan, strict=True))
        key = (obj, -total)
        if best is None or key > (best[0], -best[1]):
            best = (obj, total)
    assert best is not None
    got = {o.item_id: (o.lunch_qty, o.dinner_qty) for o in out.items}
    got_obj = sum(exact_objective(it, *got[it.item_id]) for it in items)
    assert got_obj == best[0]
    assert sum(c_l + c_d for c_l, c_d in got.values()) == best[1]  # tie-break pass


# ----------------------------------------------------------------------------- σ ≤ κ property
@pytest.mark.parametrize("sigma", [10000, 20000, 25000])
def test_br06_cooking_only_for_golden_hour_never_pays(sigma: int) -> None:
    """No dinner walk-in demand but plenty of golden-hour buyers: since σ = min(ḡ, κ) ≤ κ a portion
    cooked only for the golden hour never pays, so c_D = 0 (σ = κ is a tie -> tie-break pass;
    σ > κ given by a caller is clipped to κ)."""
    it = item(
        "A",
        sigma=sigma,
        kappa=20000,
        locked=3,
        lunch_cap=4,
        dinner_cap=10,
        wl=(2, 2, 2),
        wd=(0, 0, 0),
        gh=(10, 10, 10),
    )
    out = solve_cook_plan(CookPlanIn((it,), {}, 100, 7))
    assert out.items[0].dinner_qty == 0
    assert out.items[0].lunch_qty == 5  # L + sure walk-in demand


# ----------------------------------------------------------------------------- determinism / fallback
def test_inv12_cook_plan_is_deterministic() -> None:
    inp = random_instance(5)
    r1, r2 = solve_cook_plan(inp), solve_cook_plan(inp)
    assert r1.items == r2.items
    assert r1.meta.solver_status == r2.meta.solver_status


@pytest.mark.parametrize("seed", range(5))
def test_t3_wall_clock_fallback_never_below_locked(seed: int) -> None:
    inp = random_instance(seed)
    out = solve_cook_plan(inp, wall_time_s=0.0)
    assert out.meta.fallback_used and out.meta.solver_status == "TIMEOUT_WALL"
    check_feasible(inp, out)


def test_t3_wall_clock_fallback_is_l_plus_p50_when_resources_allow() -> None:
    it = item("A", locked=2, lunch_cap=6, dinner_cap=6, wl=(1, 3, 5, 7), wd=(0, 2, 4, 9))
    out = solve_cook_plan(CookPlanIn((it,), {}, 100, 1), wall_time_s=0.0)
    assert (out.items[0].lunch_qty, out.items[0].dinner_qty) == (2 + 3, 2)  # inverted-CDF medians


def test_t3_wall_clock_fallback_shrinks_to_fit_inventory() -> None:
    it = item("A", locked=4, lunch_cap=6, dinner_cap=6, wl=(6, 6), wd=(6, 6), bom={"G01": 100})
    out = solve_cook_plan(CookPlanIn((it,), {"G01": 500}, 100, 1), wall_time_s=0.0)
    o = out.items[0]
    assert o.lunch_qty >= 4 and o.lunch_qty + o.dinner_qty == 5


def test_t3_locked_preorders_exceeding_inventory_still_cooked() -> None:
    it = item("A", locked=5, bom={"G01": 100})
    out = solve_cook_plan(CookPlanIn((it,), {"G01": 300}, 100, 1))
    assert out.meta.solver_status == "INFEASIBLE" and out.meta.fallback_used
    assert (out.items[0].lunch_qty, out.items[0].dinner_qty) == (5, 0)


def test_t3_rejects_scenarios_of_different_lengths() -> None:
    it = item("A", wl=(1, 2), wd=(1,))
    with pytest.raises(ValueError):
        solve_cook_plan(CookPlanIn((it,), {}, 10, 1))
