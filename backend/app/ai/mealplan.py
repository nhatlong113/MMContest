"""T5 — lunch plan: assign at most one pre-order item to each day (SYSTEM_DESIGN §7.8).

CP-SAT on binaries x[d, i] with
  * Σ_i x[d, i] ≤ 1 per day,
  * no repeat of an item within any 3 consecutive plan positions (whole plan if requested),
  * at most 2 items of the same merchant in the plan.

Lexicographic objective, solved in stages on the same model (each stage fixes the previous value):
  1. number of filled days (a day is left empty only when it has no candidate or the diversity
     rules force it — this is what triggers relaxation),
  2. Σ S_i (scores compared on 6 decimals),
  3. lower total price,
  4. lexicographically smaller list of item_id (day by day).
If a day with candidates stays empty, relax in order: drop the per-merchant cap, then (whole plan →
3 consecutive positions), then 3 → 2 consecutive positions; every relaxation is reported.
Wall-clock watchdog (§16.1) → greedy assignment by score.
"""

from __future__ import annotations

import time
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass

from ortools.sat.python import cp_model

from app.ai._cpsat import (
    DET_T5,
    WALL_TIME_S,
    Deadline,
    SolveOutcome,
    make_meta,
    micro,
    solve_model,
)
from app.ai.types import MealPlanOut, PlanDayIn, PlanDayOut, Scored

MERCHANT_CAP = 2
REPEAT_WINDOW = 3
RELAXED_WINDOW = 2

EMPTY_NO_CANDIDATE = "Không có món phù hợp cho ngày này (hết chỗ, vượt ngân sách hoặc không hợp yêu cầu)"
EMPTY_DIVERSITY = "Không xếp được món mà vẫn giữ quy tắc đa dạng món/quán"
RELAX_MERCHANT = "Đã bỏ giới hạn tối đa 2 suất mỗi quán để không bỏ trống ngày"
RELAX_WHOLE_TO_3 = "Đã nới 'không lặp món cả gói' thành 'không lặp trong 3 ngày liên tiếp'"
RELAX_3_TO_2 = "Đã nới 'không lặp trong 3 ngày liên tiếp' thành 'không lặp trong 2 ngày liên tiếp'"


@dataclass(frozen=True)
class _Config:
    merchant_cap: bool
    window: int | None  # None = no repeat in the whole plan


def _conflict(cfg: _Config, d1: int, d2: int) -> bool:
    """Two plan positions share a window of `window` consecutive positions."""
    return cfg.window is None or abs(d1 - d2) <= cfg.window - 1


def _dedupe(day: PlanDayIn) -> dict[str, Scored]:
    best: dict[str, Scored] = {}
    for sc in day.candidates:
        cur = best.get(sc.candidate.item_id)
        key = (-micro(sc.score), sc.candidate.price_vnd, sc.candidate.candidate_id)
        if cur is None or key < (-micro(cur.score), cur.candidate.price_vnd, cur.candidate.candidate_id):
            best[sc.candidate.item_id] = sc
    return dict(sorted(best.items()))


Assignment = list[str | None]


def _greedy(cands: Sequence[dict[str, Scored]], cfg: _Config) -> Assignment:
    chosen: Assignment = [None] * len(cands)
    per_merchant: dict[str, int] = defaultdict(int)
    for d, dc in enumerate(cands):
        ordered = sorted(
            dc.values(), key=lambda s: (-micro(s.score), s.candidate.price_vnd, s.candidate.item_id)
        )
        for sc in ordered:
            item, merchant = sc.candidate.item_id, sc.candidate.merchant_id
            if cfg.merchant_cap and per_merchant[merchant] >= MERCHANT_CAP:
                continue
            if any(chosen[d2] == item and _conflict(cfg, d, d2) for d2 in range(d)):
                continue
            chosen[d] = item
            per_merchant[merchant] += 1
            break
    return chosen


def _solve(
    cands: Sequence[dict[str, Scored]], cfg: _Config, seed: int, deadline: Deadline
) -> tuple[Assignment | None, str, list[str]]:
    """Staged lexicographic CP-SAT solve. Returns (assignment or None, stage-1 status, notes)."""
    if not any(cands):
        return [None] * len(cands), "OPTIMAL", []
    model = cp_model.CpModel()
    x: dict[tuple[int, str], cp_model.IntVar] = {}
    for d, dc in enumerate(cands):
        for item in dc:
            x[(d, item)] = model.new_bool_var(f"x[{d},{item}]")
        day_vars = [x[(d, i)] for i in dc]
        if len(day_vars) > 1:
            model.add_at_most_one(day_vars)
    by_item: dict[str, list[int]] = defaultdict(list)
    by_merchant: dict[str, list[cp_model.IntVar]] = defaultdict(list)
    for (d, item), var in x.items():
        by_item[item].append(d)
        by_merchant[cands[d][item].candidate.merchant_id].append(var)
    n_days = len(cands)
    for item, ds in sorted(by_item.items()):
        if cfg.window is None:
            groups = [ds]
        else:
            groups = [
                [d for d in ds if t <= d < t + cfg.window] for t in range(max(1, n_days - cfg.window + 1))
            ]
        for grp in groups:
            if len(grp) > 1:
                model.add_at_most_one([x[(d, item)] for d in grp])
    if cfg.merchant_cap:
        for _, vs in sorted(by_merchant.items()):
            if len(vs) > MERCHANT_CAP:
                model.add(cp_model.LinearExpr.sum(vs) <= MERCHANT_CAP)

    keys = sorted(x)
    variables = [x[k] for k in keys]

    def expr(coefs: list[int]) -> cp_model.LinearExpr:
        return cp_model.LinearExpr.weighted_sum(variables, coefs)

    filled = expr([1] * len(keys))
    score = expr([micro(cands[d][i].score) for d, i in keys])
    price = expr([cands[d][i].candidate.price_vnd for d, i in keys])
    all_items = sorted({i for _, i in keys})
    rank = {item: r for r, item in enumerate(all_items)}
    none_rank = len(all_items)

    notes: list[str] = []
    stages: list[tuple[str, cp_model.LinearExpr | None, bool, int]] = [
        ("filled", filled, True, 0),
        ("score", score, True, 0),
        ("price", price, False, 0),
    ]
    for d, dc in enumerate(cands):
        if dc:
            stages.append((f"lex_day{d}", None, False, d))

    def solution(out: SolveOutcome) -> Assignment:
        chosen: Assignment = [None] * n_days
        for (d, item), var in x.items():
            if out.value(var):
                chosen[d] = item
        return chosen

    current: Assignment | None = None
    first_status = "OPTIMAL"
    for idx, (name, obj, maximize, day) in enumerate(stages):
        if obj is None:  # rank of the item chosen on `day` (empty day ranks last)
            day_keys = [(day, i) for i in cands[day]]
            obj = cp_model.LinearExpr.weighted_sum(
                [x[k] for k in day_keys], [rank[i] - none_rank for _, i in day_keys]
            )
        if maximize:
            model.maximize(obj)
        else:
            model.minimize(obj)
        if current is not None:
            model.clear_hints()  # type: ignore[no-untyped-call]
            for (d, item), var in x.items():
                model.add_hint(var, current[d] == item)
        out = solve_model(model, seed=seed, det_time=DET_T5, deadline=deadline)
        if idx == 0:
            first_status = out.status
            if not out.has_solution:
                return None, out.status, notes
        elif out.status != "OPTIMAL":
            notes.append(f"stage {name} {out.status}: kept previous stage")
            break
        current = solution(out)
        model.add(obj == out.value(obj))
    return current, first_status, notes


def plan_meals(
    days: list[PlanDayIn], variety_whole_plan: bool, seed: int, *, wall_time_s: float = WALL_TIME_S
) -> MealPlanOut:
    start = time.perf_counter()
    deadline = Deadline(wall_time_s)
    cands = [_dedupe(day) for day in days]

    base_window = None if variety_whole_plan else REPEAT_WINDOW
    steps: list[tuple[_Config, str | None]] = [
        (_Config(True, base_window), None),
        (_Config(False, base_window), RELAX_MERCHANT),
    ]
    if variety_whole_plan:
        steps.append((_Config(False, REPEAT_WINDOW), RELAX_WHOLE_TO_3))
    steps.append((_Config(False, RELAXED_WINDOW), RELAX_3_TO_2))

    relaxations: list[str] = []
    notes: list[str] = []
    chosen: Assignment = [None] * len(days)
    status = "OPTIMAL"
    fallback = False
    for cfg, relax in steps:
        if relax is not None:
            relaxations.append(relax)
        assignment, status, stage_notes = _solve(cands, cfg, seed, deadline)
        notes += stage_notes
        fallback = assignment is None
        chosen = _greedy(cands, cfg) if assignment is None else assignment
        if all(chosen[d] is not None for d, dc in enumerate(cands) if dc):
            break

    out_days: list[PlanDayOut] = []
    total = 0
    for day, dc, item in zip(days, cands, chosen, strict=True):
        if item is None:
            reason = EMPTY_NO_CANDIDATE if not dc else EMPTY_DIVERSITY
            out_days.append(PlanDayOut(day.date_iso, None, None, None, (), reason))
            continue
        sc = dc[item]
        total += sc.candidate.price_vnd
        out_days.append(
            PlanDayOut(day.date_iso, item, sc.candidate.merchant_id, sc.candidate.price_vnd, sc.reasons, None)
        )
    if fallback:
        notes.append("greedy assignment by score (solver unavailable)")
    meta = make_meta(
        "T5",
        start,
        status="fallback" if fallback else "ok",
        fallback_used=fallback,
        solver_status=status,
        notes=notes,
    )
    return MealPlanOut(tuple(out_days), total, tuple(relaxations), meta)
