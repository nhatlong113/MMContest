"""T4 golden-hour release (SYSTEM_DESIGN §7.9, §7.10 tie rule, BR-02, BR-04)."""

from __future__ import annotations

import itertools
import random

import pytest

from app.ai.goldenhour import _pick, recommend_golden_hour
from app.ai.types import GhOption, GoldenHourIn
from app.domain.core import price_levels
from app.domain.enums import PriceLevel

L80, L70, L60 = PriceLevel.L80, PriceLevel.L70, PriceLevel.L60
THETA = {L80: 0.10, L70: 0.15, L60: 0.20}


def worked_i0101() -> GoldenHourIn:
    """Design-review example (scratchpad t4.py), item I0101, R = 4."""
    return GoldenHourIn(
        item_id="I0101",
        list_price_vnd=40000,
        free_stock=4,
        levels=tuple(price_levels(40000, 24000)),
        lambda_vnd=26634 / 2,
        w1_scenarios=(1, 1, 2, 4, 0),
        w2_scenarios=(3, 2, 4, 9, 1),
        new_customer_scenarios={L80: (2, 2, 0, 0, 1), L70: (3, 3, 1, 0, 3), L60: (4, 4, 2, 1, 4)},
        theta=THETA,
    )


def worked_i0102() -> GoldenHourIn:
    return GoldenHourIn(
        item_id="I0102",
        list_price_vnd=30000,
        free_stock=5,
        levels=tuple(price_levels(30000, 18000)),
        lambda_vnd=10954 / 2,
        w1_scenarios=(1, 1, 1, 1, 1),
        w2_scenarios=(2, 3, 1, 3, 2),
        new_customer_scenarios={L80: (0, 1, 1, 2, 2), L70: (0, 2, 2, 3, 4), L60: (1, 2, 3, 4, 5)},
        theta=THETA,
    )


def opt(k: int, price: int | None, value: float) -> GhOption:
    level = None if price is None else L80
    return GhOption(k, level, price, 0, 0, 0, value)


# ----------------------------------------------------------------------------- regression
def test_t4_worked_example_i0101_k1_at_l70() -> None:
    out = recommend_golden_hour(worked_i0101())
    rec = out.recommended
    assert (rec.k, rec.price_level, rec.price_vnd) == (1, L70, 28000)
    assert rec.value == pytest.approx(121874.67, abs=0.01)
    assert rec.exp_revenue_vnd == 128400
    assert rec.exp_waste == 0  # 0.49 -> half-up 0
    by_key = {(o.k, o.price_vnd): o for o in out.options}
    assert by_key[(0, None)].value == pytest.approx(117346.4, abs=0.01)
    assert by_key[(0, None)].exp_revenue_vnd == 128000
    assert by_key[(1, 32000)].value == pytest.approx(121129.8, abs=0.05)


def test_t4_worked_example_i0102_k2_at_l70() -> None:
    out = recommend_golden_hour(worked_i0102())
    assert (out.recommended.k, out.recommended.price_vnd) == (2, 21000)
    assert out.recommended.value == pytest.approx(110580.87, abs=0.01)


# ----------------------------------------------------------------------------- option space
def test_br04_k0_option_present_and_full_grid_enumerated() -> None:
    inp = worked_i0101()
    out = recommend_golden_hour(inp)
    zero = [o for o in out.options if o.k == 0]
    assert len(zero) == 1 and zero[0].price_level is None and zero[0].price_vnd is None
    assert zero[0].exp_cannibalized == 0
    assert len(out.options) == 1 + inp.free_stock * len(inp.levels)
    assert out.options[0] == out.recommended
    assert {o.k for o in out.options} == set(range(inp.free_stock + 1))
    for o in out.options[1:]:  # BR-02: only prices of Λ, never above list price
        assert o.price_vnd is None or (o.price_level, o.price_vnd) in inp.levels


def test_br04_no_offer_when_walk_in_demand_covers_free_stock() -> None:
    inp = GoldenHourIn(
        "A", 40000, 3, tuple(price_levels(40000, 24000)), 10000.0,
        (2, 3, 2), (3, 3, 4), {L80: (5, 5, 5), L70: (6, 6, 6), L60: (8, 8, 8)}, THETA,
    )  # fmt: skip
    out = recommend_golden_hour(inp)
    assert out.recommended.k == 0 and out.recommended.price_vnd is None


def test_br04_zero_free_stock_has_only_k0() -> None:
    inp = GoldenHourIn("A", 40000, 0, tuple(price_levels(40000, 24000)), 1.0, (1,), (1,),
                       {L80: (1,), L70: (1,), L60: (1,)}, THETA)  # fmt: skip
    out = recommend_golden_hour(inp)
    assert len(out.options) == 1 and out.recommended.k == 0


def test_t4_sunk_cost_ignored_and_lambda_penalty() -> None:
    """value(k=0) = mean[p·min(R, W1+W2) − λ·waste], no cooking cost."""
    inp = GoldenHourIn("A", 40000, 5, ((L80, 32000),), 1000.0, (1, 0), (1, 2),
                       {L80: (0, 0)}, {L80: 0.1})  # fmt: skip
    zero = next(o for o in recommend_golden_hour(inp).options if o.k == 0)
    # s1: sell 2, waste 3; s2: sell 2, waste 3
    assert zero.value == pytest.approx(40000 * 2 - 1000 * 3)
    assert zero.exp_waste == 3 and zero.exp_revenue_vnd == 80000


def test_t4_switching_theta_only_when_offer_exists() -> None:
    """θ moves full-price demand of the window to the offer only when k > 0."""
    inp = GoldenHourIn("A", 40000, 4, ((L80, 32000),), 0.0, (0,), (4,), {L80: (0,)}, {L80: 0.5})
    by_k = {o.k: o for o in recommend_golden_hour(inp).options}
    assert by_k[0].exp_revenue_vnd == 4 * 40000  # no offer: all 4 buy at full price
    # k = 2: full-price demand 2 -> 2 sold at p; offer demand 0 + 0.5·4 = 2 -> 2 sold at 32k
    assert by_k[2].exp_revenue_vnd == 2 * 40000 + 2 * 32000
    assert by_k[2].exp_cannibalized == 2


def test_t4_exp_cannibalized_new_customers_served_first() -> None:
    """exp_cannibalized = mean_s min(θ·W2, max(0, k − G)), half-up."""
    inp = GoldenHourIn("A", 40000, 3, ((L60, 24000),), 0.0, (0, 0), (5, 0), {L60: (1, 3)}, {L60: 0.2})
    by_k = {o.k: o for o in recommend_golden_hour(inp).options}
    assert by_k[1].exp_cannibalized == 0  # k − G ≤ 0 in both scenarios
    assert by_k[3].exp_cannibalized == 1  # (min(1.0, 2) + min(0, 0)) / 2 = 0.5 -> 1


# ----------------------------------------------------------------------------- tie rule
def test_t4_tie_rule_within_one_vnd_prefers_smaller_k() -> None:
    """V(k=0) = (40000 − 8001)/2 = 15999.5 and V(k=1) = 16000: within 1 VND -> k = 0 (no offer)."""
    inp = GoldenHourIn("A", 40000, 1, ((L60, 16000),), 8001.0, (1, 0), (0, 0), {L60: (1, 1)}, {L60: 0.2})
    out = recommend_golden_hour(inp)
    values = {o.k: o.value for o in out.options}
    assert values[1] - values[0] == pytest.approx(0.5)
    assert out.recommended.k == 0


def test_t4_tie_rule_is_transitive_not_pairwise() -> None:
    """k=0 is within 1 VND of k=1 and k=1 of k=2, but k=0 is 1.5 below V*: only {k=1, k=2} tie."""
    options = [opt(0, None, 100.0), opt(1, 32000, 100.8), opt(2, 32000, 101.5)]
    for perm in itertools.permutations(options):
        assert _pick(list(perm)).k == 1


def test_t4_tie_rule_highest_price_for_same_k() -> None:
    options = [opt(2, 24000, 500.0), opt(2, 32000, 499.5), opt(2, 28000, 500.0), opt(3, 32000, 500.4)]
    for perm in itertools.permutations(options):
        chosen = _pick(list(perm))
        assert (chosen.k, chosen.price_vnd) == (2, 32000)


def test_t4_recommendation_independent_of_level_order() -> None:
    base = worked_i0102()
    levels = list(base.levels)
    rng = random.Random(0)
    for _ in range(5):
        rng.shuffle(levels)
        shuffled = GoldenHourIn(
            base.item_id, base.list_price_vnd, base.free_stock, tuple(levels), base.lambda_vnd,
            base.w1_scenarios, base.w2_scenarios, base.new_customer_scenarios, base.theta,
        )  # fmt: skip
        out = recommend_golden_hour(shuffled)
        assert (out.recommended.k, out.recommended.price_vnd) == (2, 21000)


def test_t4_options_sorted_best_first() -> None:
    out = recommend_golden_hour(worked_i0101())
    rest = out.options[1:]
    keys = [(-o.value, o.k, -(o.price_vnd or 0)) for o in rest]
    assert keys == sorted(keys)
    assert out.recommended.value >= max(o.value for o in out.options) - 1


def test_t4_rejects_inconsistent_scenarios() -> None:
    inp = GoldenHourIn("A", 40000, 2, ((L80, 32000),), 1.0, (1, 2), (1,), {L80: (0, 0)}, {L80: 0.1})
    with pytest.raises(ValueError):
        recommend_golden_hour(inp)
