"""T3 — two-batch cook plan (SYSTEM_DESIGN §7.7, BR-06, INV-07).

For one item and one scenario the best use of a given (c_L, c_D) is greedy and unique:
walk-ins first (p > σ), then golden hour, the rest is waste. Hence the scenario part of the §7.7
objective is a separable function of (c_L, c_D) that we tabulate exactly with numpy for every
allowed value; CP-SAT then chooses one value per item and batch (one-hot) under the ingredient
and capacity constraints. This is the §7.7 model with the per-scenario variables eliminated, so
the model stays tiny whatever S is.

Objective scaled by 2S to integers:
  Σ_s [2p·(x_L + x_D) + 2σ·v − κ·(w_L + w_D) − 2μ·(W_L − x_L + W_D − x_D)] − 2S·κ·(c_L + c_D)
  (λ = κ/2, σ ≤ κ enforced, μ = goodwill cost of a turned-away walk-in)
Pass 2 (tie-break) minimises Σ (c_L + c_D) subject to objective ≥ O*.
"""

from __future__ import annotations

import time
from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np
import numpy.typing as npt
from ortools.sat.python import cp_model

from app.ai._cpsat import (
    DET_T3_PASS1,
    DET_T3_PASS2,
    WALL_TIME_S,
    Deadline,
    SolveOutcome,
    make_meta,
    quantile_inverted_cdf,
    round_half_up_frac,
    solve_model,
)
from app.ai.types import CookItemIn, CookItemOut, CookPlanIn, CookPlanOut

IntArray = npt.NDArray[np.int64]


@dataclass(frozen=True)
class _Prepared:
    item: CookItemIn
    sigma: int  # min(σ, κ): a portion cooked only for the golden hour never pays
    w_lunch: IntArray
    w_dinner: IntArray
    gh: IntArray
    f_lunch: tuple[int, ...]  # scaled objective for c_L = L + e, e = 0..lunch_cap
    f_dinner: tuple[int, ...]  # scaled objective for c_D = d, d = 0..dinner_cap


def _arr(values: Sequence[int]) -> IntArray:
    return np.asarray(values, dtype=np.int64)


def _prepare(item: CookItemIn, n_scen: int) -> _Prepared:
    if item.locked_preorders < 0 or item.lunch_cap < 0 or item.dinner_cap < 0:
        raise ValueError(f"{item.item_id}: negative L or cap")
    if item.list_price_vnd <= 0 or item.kappa_vnd < 0 or item.gh_value_vnd < 0:
        raise ValueError(f"{item.item_id}: invalid prices")
    if any(q < 0 for q in item.bom.values()):
        raise ValueError(f"{item.item_id}: negative BOM")
    wl, wd, g = _arr(item.walk_lunch_scenarios), _arr(item.walk_dinner_scenarios), _arr(item.gh_scenarios)
    if not (len(wl) == len(wd) == len(g) == n_scen):
        raise ValueError(f"{item.item_id}: scenario arrays must all have length S={n_scen}")
    if (wl < 0).any() or (wd < 0).any() or (g < 0).any():
        raise ValueError(f"{item.item_id}: negative scenario demand")
    p, kappa, mu = item.list_price_vnd, item.kappa_vnd, item.shortage_cost_vnd
    if mu < 0:
        raise ValueError(f"{item.item_id}: negative shortage cost")
    sigma = min(item.gh_value_vnd, kappa)
    lam2 = kappa if item.waste_penalty_vnd is None else 2 * item.waste_penalty_vnd  # 2λ

    extra = np.arange(item.lunch_cap + 1, dtype=np.int64)[:, None]  # c_L − L
    x_l = np.minimum(extra, wl[None, :])
    w_l = extra - x_l
    lost_l = wl[None, :] - x_l
    f_l = (2 * p * x_l - lam2 * w_l - 2 * mu * lost_l).sum(axis=1) - 2 * n_scen * kappa * (
        item.locked_preorders + extra[:, 0]
    )

    c_d = np.arange(item.dinner_cap + 1, dtype=np.int64)[:, None]
    x_d = np.minimum(c_d, wd[None, :])
    v = np.minimum(c_d - x_d, g[None, :])
    w_d = c_d - x_d - v
    lost_d = wd[None, :] - x_d
    f_d = (2 * p * x_d + 2 * sigma * v - lam2 * w_d - 2 * mu * lost_d).sum(axis=1) - 2 * n_scen * kappa * c_d[
        :, 0
    ]
    return _Prepared(item, sigma, wl, wd, g, tuple(int(x) for x in f_l), tuple(int(x) for x in f_d))


def _usage(prep: Sequence[_Prepared], plan: Sequence[tuple[int, int]]) -> tuple[dict[str, int], int]:
    used: dict[str, int] = {}
    total = 0
    for pr, (c_l, c_d) in zip(prep, plan, strict=True):
        total += c_l + c_d
        for j, q in pr.item.bom.items():
            used[j] = used.get(j, 0) + q * (c_l + c_d)
    return used, total


def _violations(inp: CookPlanIn, prep: Sequence[_Prepared], plan: Sequence[tuple[int, int]]) -> set[str]:
    """Names of violated resources ('__capacity__' or ingredient ids)."""
    used, total = _usage(prep, plan)
    out = {j for j, q in used.items() if q > inp.inventory.get(j, 0)}
    if total > inp.capacity:
        out.add("__capacity__")
    return out


@dataclass
class _Built:
    model: cp_model.CpModel
    lunch: list[list[cp_model.IntVar]]
    dinner: list[list[cp_model.IntVar]]
    objective: cp_model.LinearExpr
    cooked: cp_model.LinearExpr  # Σ (c_L + c_D) − Σ L


def _build(inp: CookPlanIn, prep: Sequence[_Prepared]) -> _Built:
    model = cp_model.CpModel()
    lunch: list[list[cp_model.IntVar]] = []
    dinner: list[list[cp_model.IntVar]] = []
    obj_vars: list[cp_model.IntVar] = []
    obj_coefs: list[int] = []
    cook_vars: list[cp_model.IntVar] = []
    cook_coefs: list[int] = []
    res_terms: dict[str, tuple[list[cp_model.IntVar], list[int]]] = {}
    locked_total = 0
    locked_use: dict[str, int] = {}
    for i, pr in enumerate(prep):
        it = pr.item
        bl = [model.new_bool_var(f"cL[{i}]={it.locked_preorders + e}") for e in range(it.lunch_cap + 1)]
        bd = [model.new_bool_var(f"cD[{i}]={d}") for d in range(it.dinner_cap + 1)]
        model.add_exactly_one(bl)
        model.add_exactly_one(bd)
        lunch.append(bl)
        dinner.append(bd)
        obj_vars += bl + bd
        obj_coefs += list(pr.f_lunch) + list(pr.f_dinner)
        amounts = list(range(it.lunch_cap + 1)) + list(range(it.dinner_cap + 1))
        cook_vars += bl + bd
        cook_coefs += amounts
        locked_total += it.locked_preorders
        for j, q in it.bom.items():
            if q == 0:
                continue
            vs, cs = res_terms.setdefault(j, ([], []))
            vs += bl + bd
            cs += [q * a for a in amounts]
            locked_use[j] = locked_use.get(j, 0) + q * it.locked_preorders
    for j, (vs, cs) in sorted(res_terms.items()):
        # Σ_i BOM_ij (c_L + c_D) ≤ Inv_j  (the L part is constant)
        model.add(cp_model.LinearExpr.weighted_sum(vs, cs) <= inp.inventory.get(j, 0) - locked_use[j])
    cooked = cp_model.LinearExpr.weighted_sum(cook_vars, cook_coefs)
    model.add(cooked <= inp.capacity - locked_total)
    objective = cp_model.LinearExpr.weighted_sum(obj_vars, obj_coefs)
    return _Built(model, lunch, dinner, objective, cooked)


def _read_plan(built: _Built, outcome: SolveOutcome, prep: Sequence[_Prepared]) -> list[tuple[int, int]]:
    plan: list[tuple[int, int]] = []
    for i, pr in enumerate(prep):
        e = next(k for k, b in enumerate(built.lunch[i]) if outcome.value(b))
        d = next(k for k, b in enumerate(built.dinner[i]) if outcome.value(b))
        plan.append((pr.item.locked_preorders + e, d))
    return plan


def _hint(built: _Built, prep: Sequence[_Prepared], plan: Sequence[tuple[int, int]]) -> None:
    for i, (pr, (c_l, c_d)) in enumerate(zip(prep, plan, strict=True)):
        for e, b in enumerate(built.lunch[i]):
            built.model.add_hint(b, e == c_l - pr.item.locked_preorders)
        for d, b in enumerate(built.dinner[i]):
            built.model.add_hint(b, d == c_d)


def _heuristic(inp: CookPlanIn, prep: Sequence[_Prepared]) -> list[tuple[int, int]]:
    """§16.1 fallback: c = L + P50(W) per batch (capped by BR-06), then shrink the P50 parts one
    portion at a time (largest first, item_id order, dinner first) until ingredients and capacity
    fit. Never below L."""
    extra = [
        [
            min(pr.item.lunch_cap, quantile_inverted_cdf(pr.w_lunch.tolist(), 0.5)),
            min(pr.item.dinner_cap, quantile_inverted_cdf(pr.w_dinner.tolist(), 0.5)),
        ]
        for pr in prep
    ]

    def plan() -> list[tuple[int, int]]:
        return [(pr.item.locked_preorders + e[0], e[1]) for pr, e in zip(prep, extra, strict=True)]

    while violated := _violations(inp, prep, plan()):
        best: tuple[int, int, int, int] | None = None  # (−extra, item order, batch order, ...)
        for i, pr in enumerate(prep):
            uses = "__capacity__" in violated or any(
                pr.item.bom.get(j, 0) > 0 for j in violated if j != "__capacity__"
            )
            if not uses:
                continue
            for batch in (1, 0):  # dinner first
                if extra[i][batch] > 0:
                    cand = (-extra[i][batch], i, 0 if batch == 1 else 1, batch)
                    if best is None or cand < best:
                        best = cand
        if best is None:  # only the locked pre-orders are left (pre-checked as feasible)
            break
        extra[best[1]][best[3]] -= 1
    return plan()


def _output(
    prep: Sequence[_Prepared], plan: Sequence[tuple[int, int]], n_scen: int
) -> tuple[CookItemOut, ...]:
    out: list[CookItemOut] = []
    for pr, (c_l, c_d) in zip(prep, plan, strict=True):
        it = pr.item
        e = c_l - it.locked_preorders
        x_l = np.minimum(e, pr.w_lunch)
        w_l = e - x_l
        x_d = np.minimum(c_d, pr.w_dinner)
        v = np.minimum(c_d - x_d, pr.gh)
        w_d = c_d - x_d - v
        walk = int((x_l + x_d).sum())
        gh = int(v.sum())
        waste = int((w_l + w_d).sum())
        # money: p_pre·L + E[p·x + ḡ·v] − κ·c, exact half-up
        profit_num = (
            it.preorder_price_vnd * it.locked_preorders * n_scen
            + it.list_price_vnd * walk
            + it.gh_price_vnd * gh
            - it.kappa_vnd * (c_l + c_d) * n_scen
        )
        out.append(
            CookItemOut(
                item_id=it.item_id,
                lunch_qty=c_l,
                dinner_qty=c_d,
                expected_walk_sales=round_half_up_frac(walk, n_scen),
                expected_gh_sales=round_half_up_frac(gh, n_scen),
                expected_waste=round_half_up_frac(waste, n_scen),
                expected_profit_vnd=round_half_up_frac(profit_num, n_scen),
            )
        )
    return tuple(out)


def solve_cook_plan(inp: CookPlanIn, *, wall_time_s: float = WALL_TIME_S) -> CookPlanOut:
    start = time.perf_counter()
    deadline = Deadline(wall_time_s)
    items = sorted(inp.items, key=lambda it: it.item_id)
    if len({it.item_id for it in items}) != len(items):
        raise ValueError("duplicate item_id")
    if not items:
        return CookPlanOut((), make_meta("T3", start, solver_status="OPTIMAL"))
    n_scen = len(items[0].walk_lunch_scenarios)
    if n_scen == 0:
        raise ValueError("at least one scenario is required")
    prep = [_prepare(it, n_scen) for it in items]

    locked_plan = [(pr.item.locked_preorders, 0) for pr in prep]
    if _violations(inp, prep, locked_plan):
        # BR-09 / BR-13 should make this impossible; the locked pre-orders must be cooked anyway
        meta = make_meta(
            "T3",
            start,
            status="fallback",
            fallback_used=True,
            solver_status="INFEASIBLE",
            notes=("locked pre-orders exceed inventory or capacity: c_L = L, c_D = 0",),
        )
        return CookPlanOut(_output(prep, locked_plan, n_scen), meta)

    b1 = _build(inp, prep)
    b1.model.maximize(b1.objective)
    _hint(b1, prep, locked_plan)
    out1 = solve_model(b1.model, seed=inp.seed, det_time=DET_T3_PASS1, deadline=deadline)
    if not out1.has_solution:
        plan = _heuristic(inp, prep)
        meta = make_meta(
            "T3",
            start,
            status="fallback",
            fallback_used=True,
            solver_status=out1.status,
            notes=("fallback c = L + P50(W) per batch, reduced to fit resources",),
        )
        return CookPlanOut(_output(prep, plan, n_scen), meta)
    plan = _read_plan(b1, out1, prep)
    o_star = out1.value(b1.objective)
    notes = [f"pass1 {out1.status} objective_2S={o_star}"]

    b2 = _build(inp, prep)
    b2.model.add(b2.objective >= o_star)
    b2.model.minimize(b2.cooked)
    _hint(b2, prep, plan)
    out2 = solve_model(b2.model, seed=inp.seed, det_time=DET_T3_PASS2, deadline=deadline)
    if out2.status == "OPTIMAL":
        plan = _read_plan(b2, out2, prep)
        notes.append("pass2 OPTIMAL (min total cooked)")
    else:
        notes.append(f"pass2 {out2.status}: kept pass-1 plan")
    meta = make_meta("T3", start, solver_status=out1.status, notes=notes)
    return CookPlanOut(_output(prep, plan, n_scen), meta)
