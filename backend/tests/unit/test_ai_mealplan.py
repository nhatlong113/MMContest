"""T5 lunch plan (SYSTEM_DESIGN §7.8, BR-26, INV-12)."""

from __future__ import annotations

import itertools
from collections import Counter

import numpy as np
import pytest

from app.ai.mealplan import (
    EMPTY_DIVERSITY,
    EMPTY_NO_CANDIDATE,
    RELAX_3_TO_2,
    RELAX_MERCHANT,
    RELAX_WHOLE_TO_3,
    plan_meals,
)
from app.ai.types import Candidate, MealPlanOut, PlanDayIn, Scored

DATES = ("2026-12-14", "2026-12-15", "2026-12-16", "2026-12-17", "2026-12-18")


def sc(item_id: str, merchant: str, price: int, score: float) -> Scored:
    cand = Candidate(
        candidate_id=item_id, item_id=item_id, merchant_id=merchant, name=item_id, description="",
        tags=(), category="com", is_spicy=False, is_vegetarian=False, allergens=(),
        list_price_vnd=price + 4000, price_vnd=price, available=10, walk_distance_m=200,
    )  # fmt: skip
    return Scored(cand, round(score, 6), 0.5, 0.5, 1.0, (f"Vừa ngân sách: {price}",))


def days_of(*cands: tuple[Scored, ...]) -> list[PlanDayIn]:
    return [PlanDayIn(DATES[d], c) for d, c in enumerate(cands)]


def check_constraints(out: MealPlanOut, window: int | None, merchant_cap: bool) -> None:
    items = [d.item_id for d in out.days]
    for d1, d2 in itertools.combinations(range(len(items)), 2):
        if items[d1] is not None and items[d1] == items[d2]:
            assert window is not None and d2 - d1 >= window, f"repeat of {items[d1]}"
    if merchant_cap:
        counts = Counter(d.merchant_id for d in out.days if d.merchant_id is not None)
        assert all(c <= 2 for c in counts.values())
    assert out.total_vnd == sum(d.price_vnd or 0 for d in out.days)


# ----------------------------------------------------------------------------- brute force
def brute_force(days: list[PlanDayIn], variety_whole_plan: bool) -> tuple[list[str | None], list[str]]:
    """Independent reference: enumerate every assignment, same lexicographic order and relaxations."""
    options = [[None, *sorted({c.candidate.item_id for c in d.candidates})] for d in days]
    by_item = [{c.candidate.item_id: c for c in d.candidates} for d in days]
    all_items = sorted({i for opts in options for i in opts if i is not None})
    configs: list[tuple[bool, int | None, str | None]] = [(True, None if variety_whole_plan else 3, None)]
    configs.append((False, configs[0][1], RELAX_MERCHANT))
    if variety_whole_plan:
        configs.append((False, 3, RELAX_WHOLE_TO_3))
    configs.append((False, 2, RELAX_3_TO_2))
    relax: list[str] = []
    best: list[str | None] = [None] * len(days)
    for cap, window, msg in configs:
        if msg:
            relax.append(msg)
        best_key = None
        for assign in itertools.product(*options):
            ok = True
            for d1, d2 in itertools.combinations(range(len(days)), 2):
                if (
                    assign[d1] is not None
                    and assign[d1] == assign[d2]
                    and (window is None or d2 - d1 < window)
                ):
                    ok = False
            merchants = Counter(by_item[d][i].candidate.merchant_id for d, i in enumerate(assign) if i)
            if cap and any(c > 2 for c in merchants.values()):
                ok = False
            if not ok:
                continue
            chosen = [by_item[d][i] for d, i in enumerate(assign) if i]
            key = (
                -len(chosen),
                -sum(round(c.score * 1_000_000) for c in chosen),
                sum(c.candidate.price_vnd for c in chosen),
                [all_items.index(i) if i else len(all_items) for i in assign],
            )
            if best_key is None or key < best_key:
                best_key, best = key, list(assign)
        if all(best[d] is not None for d in range(len(days)) if days[d].candidates):
            break
    return best, relax


def random_days(seed: int) -> list[PlanDayIn]:
    rng = np.random.default_rng(seed)
    pool = [(f"I{k:02d}", f"M{k % 3}", int(rng.integers(25, 45)) * 1000) for k in range(6)]
    scores = {i: round(float(rng.choice([0.5, 0.6, 0.7, 0.8])), 6) for i, _, _ in pool}
    days = []
    for _ in range(5):
        picks = rng.choice(len(pool), size=int(rng.integers(0, 4)), replace=False)
        days.append(tuple(sc(pool[p][0], pool[p][1], pool[p][2], scores[pool[p][0]]) for p in sorted(picks)))
    return days_of(*days)


@pytest.mark.parametrize("seed", range(12))
@pytest.mark.parametrize("whole", [False, True])
def test_t5_matches_brute_force_with_tie_breaks_and_relaxations(seed: int, whole: bool) -> None:
    days = random_days(seed)
    out = plan_meals(days, whole, seed)
    expected, relax = brute_force(days, whole)
    assert [d.item_id for d in out.days] == expected
    assert list(out.relaxations) == relax


# ----------------------------------------------------------------------------- constraints
def test_t5_one_item_per_day_no_repeat_in_3_positions_and_merchant_cap() -> None:
    a, b, c, d = (
        sc("A", "M1", 30000, 0.9),
        sc("B", "M1", 30000, 0.8),
        sc("C", "M2", 30000, 0.7),
        sc("D", "M3", 30000, 0.6),
    )
    days = days_of(*([(a, b, c, d)] * 5))
    out = plan_meals(days, False, 1)
    assert out.relaxations == ()
    check_constraints(out, 3, True)
    assert all(day.item_id is not None for day in out.days)
    # M1 (A, B) at most twice -> A twice (3 positions apart), C twice, D once: score 3.8;
    # among equal plans the lexicographically smallest item list wins
    assert [day.item_id for day in out.days] == ["A", "C", "D", "A", "C"]


def test_t5_variety_whole_plan_never_repeats() -> None:
    items = [sc(f"I{k}", f"M{k}", 30000, 0.5 + k / 100) for k in range(6)]
    days = days_of(*([tuple(items)] * 5))
    out = plan_meals(days, True, 1)
    chosen = [d.item_id for d in out.days]
    assert len(set(chosen)) == 5 and None not in chosen
    check_constraints(out, None, True)


def test_t5_relaxation_drops_merchant_cap_first() -> None:
    a, b, c = sc("A", "M1", 30000, 0.9), sc("B", "M1", 31000, 0.8), sc("C", "M1", 32000, 0.7)
    out = plan_meals(days_of((a, b, c), (a, b, c), (a, b, c)), False, 1)
    assert out.relaxations == (RELAX_MERCHANT,)
    assert sorted(d.item_id or "" for d in out.days) == ["A", "B", "C"]


def test_t5_relaxation_then_shrinks_window_3_to_2() -> None:
    a, b = sc("A", "M1", 30000, 0.9), sc("B", "M2", 30000, 0.8)
    out = plan_meals(days_of((a, b), (a, b), (a, b)), False, 1)
    assert out.relaxations == (RELAX_MERCHANT, RELAX_3_TO_2)
    assert [d.item_id for d in out.days] == ["A", "B", "A"]


def test_t5_whole_plan_relaxes_to_3_positions_before_2() -> None:
    a, b, c = sc("A", "M1", 30000, 0.9), sc("B", "M2", 30000, 0.8), sc("C", "M3", 30000, 0.7)
    out = plan_meals(days_of(*([(a, b, c)] * 4)), True, 1)
    assert out.relaxations == (RELAX_MERCHANT, RELAX_WHOLE_TO_3)
    check_constraints(out, 3, False)
    assert all(d.item_id is not None for d in out.days)


def test_t5_day_without_candidates_is_empty_without_relaxation() -> None:
    a, b = sc("A", "M1", 30000, 0.9), sc("B", "M2", 30000, 0.8)
    out = plan_meals(days_of((a,), (), (b,)), False, 1)
    assert out.relaxations == ()
    assert out.days[1].item_id is None and out.days[1].empty_reason == EMPTY_NO_CANDIDATE
    assert out.days[0].reasons == a.reasons
    assert out.total_vnd == 60000


def test_t5_day_empty_after_all_relaxations_explains_diversity() -> None:
    a = sc("A", "M1", 30000, 0.9)
    out = plan_meals(days_of((a,), (a,)), False, 1)
    assert [d.item_id for d in out.days] == ["A", None]
    assert out.days[1].empty_reason == EMPTY_DIVERSITY
    assert out.relaxations == (RELAX_MERCHANT, RELAX_3_TO_2)


# ----------------------------------------------------------------------------- tie-breaks
def test_t5_tie_on_score_prefers_lower_total_price() -> None:
    cheap, dear = sc("Z", "M1", 25000, 0.8), sc("A", "M2", 35000, 0.8)
    out = plan_meals(days_of((cheap, dear)), False, 1)
    assert out.days[0].item_id == "Z"


def test_t5_tie_on_score_and_price_prefers_smaller_item_ids() -> None:
    x, y = sc("I02", "M1", 30000, 0.8), sc("I01", "M2", 30000, 0.8)
    out = plan_meals(days_of((x, y), (x, y)), False, 1)
    assert [d.item_id for d in out.days] == ["I01", "I02"]


def test_t5_scores_compared_on_6_decimals() -> None:
    x, y = sc("I02", "M1", 30000, 0.8000001), sc("I01", "M2", 30000, 0.8)
    out = plan_meals(
        days_of(
            (x, y),
        ),
        False,
        1,
    )
    assert out.days[0].item_id == "I01"  # 0.8000001 rounds to 0.8: tie -> item_id


# ----------------------------------------------------------------------------- fallback / determinism
def test_t5_greedy_fallback_on_wall_clock_respects_constraints() -> None:
    days = random_days(3)
    out = plan_meals(days, False, 3, wall_time_s=0.0)
    assert out.meta.fallback_used and out.meta.solver_status == "TIMEOUT_WALL"
    window = 3 if not out.relaxations or out.relaxations[-1] != RELAX_3_TO_2 else 2
    check_constraints(out, window, RELAX_MERCHANT not in out.relaxations)


def test_inv12_meal_plan_is_deterministic() -> None:
    days = random_days(7)
    r1, r2 = plan_meals(days, False, 7), plan_meals(days, False, 7)
    assert (r1.days, r1.total_vnd, r1.relaxations) == (r2.days, r2.total_vnd, r2.relaxations)
