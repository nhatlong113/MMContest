"""T1 — ingredient needs (SYSTEM_DESIGN.md §7.6), BR-13."""

from __future__ import annotations

import numpy as np
import pytest

from app.ai.ingredients import IngredientNeed, ingredient_needs, ingredient_needs_with_meta
from app.ai.scenarios import poisson_samples, quantile_inverted_cdf, sample_from_quantiles
from app.ai.types import Quantiles

BOM = {"A": {"G1": 100, "G2": 10}, "B": {"G1": 50}}
LOCKED = {"A": 2, "B": 1}
WALK = {"A": [0, 1, 2, 3], "B": [3, 2, 1, 0]}
SAME_DAY = {"A": [0, 0, 1, 0], "B": [0, 1, 0, 0]}
INVENTORY = {"G1": 150}


def test_t1_need_min_and_need_recommended_on_a_tiny_example() -> None:
    # Need_G1^s = 100·(2 + W_A + D_A) + 50·(1 + W_B + D_B) = [400, 500, 600, 550]
    # Need_G2^s = 10·(2 + W_A + D_A)                         = [20, 30, 50, 50]
    needs = ingredient_needs(LOCKED, WALK, SAME_DAY, BOM, INVENTORY, alpha=0.75)
    assert needs == {
        "G1": IngredientNeed(need_min=100, need_recommended=400),  # Q_0.75 = 550 (rank 3 of 4) − 150
        "G2": IngredientNeed(need_min=20, need_recommended=50),
    }
    assert list(needs) == ["G1", "G2"]
    half = ingredient_needs(LOCKED, WALK, SAME_DAY, BOM, INVENTORY, alpha=0.5)
    assert half["G1"] == (100, 350)  # Q_0.5 = 500 − 150
    assert half["G2"] == (20, 30)


def test_t1_is_quantile_of_the_ingredient_total_not_sum_of_item_quantiles() -> None:
    bom = {"A": {"G": 1}, "B": {"G": 1}}
    walk = {"A": list(range(10)), "B": list(range(9, -1, -1))}  # perfectly anti-correlated
    zeros = {"A": [0] * 10, "B": [0] * 10}
    needs = ingredient_needs({}, walk, zeros, bom, {}, alpha=0.9)
    sum_of_quantiles = quantile_inverted_cdf(walk["A"], 0.9) + quantile_inverted_cdf(walk["B"], 0.9)
    assert sum_of_quantiles == 16
    assert needs["G"].need_recommended == 9  # every scenario needs exactly 9

    # and the other way round: rare peaks of different items in different scenarios
    walk2 = {"A": [0] * 9 + [10], "B": [10] + [0] * 9}
    needs2 = ingredient_needs({}, walk2, zeros, bom, {}, alpha=0.9)
    assert quantile_inverted_cdf(walk2["A"], 0.9) + quantile_inverted_cdf(walk2["B"], 0.9) == 0
    assert needs2["G"].need_recommended == 10


def test_br13_need_min_covers_locked_preorders_and_need_rec_is_never_below_it() -> None:
    needs = ingredient_needs({"A": 5}, {"A": [0, 0]}, {"A": [0, 0]}, {"A": {"G1": 30}}, {"G1": 20}, alpha=0.9)
    assert needs["G1"] == (130, 130)
    rich = ingredient_needs(LOCKED, WALK, SAME_DAY, BOM, {"G1": 10_000, "G2": 10_000}, alpha=0.9)
    assert rich == {"G1": (0, 0), "G2": (0, 0)}
    g = np.random.default_rng(3)
    for _ in range(30):
        inv = {"G1": int(g.integers(0, 800)), "G2": int(g.integers(0, 80))}
        for need_min, need_rec in ingredient_needs(LOCKED, WALK, SAME_DAY, BOM, inv, alpha=0.75).values():
            assert 0 <= need_min <= need_rec


def test_t1_with_sg_scenarios_matches_a_direct_computation() -> None:
    bom = {"I1": {"G01": 180, "G02": 150}, "I2": {"G01": 200, "G03": 60}}
    q = {"I1": Quantiles(20, 30, 36, 44), "I2": Quantiles(8, 14, 18, 23)}
    walk = {i: sample_from_quantiles(q[i], (42, i, "walk_in")) for i in bom}
    same_day = {i: poisson_samples(1.5, (42, i, "preorder_same_day")) for i in bom}
    locked = {"I1": 4, "I2": 2}
    inventory = {"G01": 3000, "G02": 500}
    needs = ingredient_needs(locked, walk, same_day, bom, inventory, alpha=0.9)
    total_g01 = 180 * (4 + walk["I1"] + same_day["I1"]) + 200 * (2 + walk["I2"] + same_day["I2"])
    rank = 180  # ceil(0.9 × 200)
    assert needs["G01"].need_recommended == int(np.sort(total_g01)[rank - 1]) - 3000
    assert needs["G01"].need_min == 0  # 180·4 + 200·2 = 1120 ≤ 3000
    assert needs["G03"].need_min == 120


def test_t1_rejects_inconsistent_inputs() -> None:
    with pytest.raises(ValueError):  # different S
        ingredient_needs({}, {"A": [1, 2]}, {"A": [1]}, {"A": {"G": 1}}, {})
    with pytest.raises(ValueError):  # item without a BOM
        ingredient_needs({"Z": 1}, {"A": [1]}, {"A": [1]}, {"A": {"G": 1}}, {})
    with pytest.raises(ValueError):  # missing scenarios
        ingredient_needs({}, {}, {"A": [1]}, {"A": {"G": 1}}, {})
    with pytest.raises(ValueError):  # negative scenario
        ingredient_needs({}, {"A": [-1]}, {"A": [1]}, {"A": {"G": 1}}, {})
    with pytest.raises(ValueError):
        ingredient_needs({}, {"A": [1]}, {"A": [1]}, {"A": {"G": 1}}, {}, alpha=0.0)
    with pytest.raises(ValueError):
        ingredient_needs({}, {"A": [1]}, {"A": [1]}, {"A": {"G": 1}}, {"G": -1})


def test_t1_run_meta() -> None:
    needs, meta = ingredient_needs_with_meta(LOCKED, WALK, SAME_DAY, BOM, INVENTORY, alpha=0.75)
    assert needs["G1"] == (100, 400)
    assert meta.module == "T1"
    assert meta.status == "ok"
    assert meta.latency_ms >= 0
