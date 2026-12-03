"""T2a / T2 group buy (SYSTEM_DESIGN §7.6, BR-14, INV-05, INV-12)."""

from __future__ import annotations

from collections import defaultdict

import numpy as np
import pytest

from app.ai.groupbuy import (
    STATUS_FALLBACK,
    availability_after,
    compute_quotas,
    solve_group,
    solve_standalone,
)
from app.ai.types import GroupBuyResult, MerchantNeed, PriceTier, StandaloneResult, SupplierOfferIn

SEED = 42


def offer(
    s: str, j: str, pack: int, avail: int | None, fee: int, tiers: list[tuple[int, int]]
) -> SupplierOfferIn:
    return SupplierOfferIn(
        s, j, pack, avail, fee, tuple(PriceTier(i + 1, mn, pr) for i, (mn, pr) in enumerate(tiers))
    )


def worked_offers() -> list[SupplierOfferIn]:
    """Worked example of the design review (scratchpad t2.py / run2.py)."""
    return [
        offer("S01", "G01", 1000, 6, 20000, [(1, 160000), (4, 140000)]),
        offer("S02", "G02", 5000, None, 15000, [(1, 90000), (3, 80000)]),
        offer("S02", "G03", 30, None, 15000, [(1, 105000), (3, 90000)]),
        offer("RETAIL", "G01", 100, None, 0, [(1, 20000)]),
        offer("RETAIL", "G02", 1000, None, 0, [(1, 22000)]),
        offer("RETAIL", "G03", 1, None, 0, [(1, 4000)]),
    ]


WORKED_NEEDS = [
    MerchantNeed("M01", {"G01": 3600, "G02": 6100, "G03": 28}),
    MerchantNeed("M02", {"G01": 3750, "G03": 14}),
]


def run_cycle(
    merchants: list[MerchantNeed], offers: list[SupplierOfferIn], **kw: float
) -> tuple[dict[str, StandaloneResult], GroupBuyResult]:
    quotas = compute_quotas(offers, {m.merchant_id: m.needs for m in merchants})
    standalone = {m.merchant_id: solve_standalone(m, offers, quotas[m.merchant_id], SEED) for m in merchants}
    return standalone, solve_group(merchants, offers, standalone, {}, SEED, **kw)


def received_units(result: GroupBuyResult, offers: list[SupplierOfferIn]) -> dict[tuple[str, str], int]:
    pack = {(o.supplier_id, o.ingredient_id): o.pack_size for o in offers}
    out: dict[tuple[str, str], int] = defaultdict(int)
    for a in result.allocations:
        out[(a.merchant_id, a.ingredient_id)] += a.packs * pack[(a.supplier_id, a.ingredient_id)]
    return out


def random_instance(seed: int) -> tuple[list[MerchantNeed], list[SupplierOfferIn]]:
    rng = np.random.default_rng(seed)
    ings = ["G01", "G02", "G03"]
    offers: list[SupplierOfferIn] = []
    for s_idx, s in enumerate(["S01", "S02"]):
        fee = int(rng.integers(1, 4)) * 10000
        for j in ings:
            if rng.random() < 0.3:
                continue
            pack = int(rng.choice([500, 1000, 2000]))
            p1 = int(rng.integers(80, 200)) * 1000
            p2 = p1 - int(rng.integers(5, 30)) * 1000
            m2 = int(rng.integers(2, 6))
            avail = None if rng.random() < 0.5 else int(rng.integers(2, 12))
            offers.append(offer(s, j, pack, avail, fee + s_idx, [(1, p1), (m2, p2)]))
    for j in ings:  # virtual retail market: always feasible
        offers.append(offer("RETAIL", j, 100, None, 0, [(1, int(rng.integers(15, 30)) * 1000)]))
    merchants = [
        MerchantNeed(f"M0{k}", {j: int(rng.integers(0, 40)) * 100 for j in ings}) for k in range(1, 4)
    ]
    return merchants, offers


# ----------------------------------------------------------------------------- quotas
def test_t2_quota_floor_split_sums_to_at_most_avail() -> None:
    q = compute_quotas(worked_offers(), {m.merchant_id: m.needs for m in WORKED_NEEDS})
    assert q["M01"][("S01", "G01")] == 2  # ⌊6 × 3600 / 7350⌋
    assert q["M02"][("S01", "G01")] == 3  # ⌊6 × 3750 / 7350⌋
    assert q["M01"][("S01", "G01")] + q["M02"][("S01", "G01")] <= 6
    assert ("RETAIL", "G01") not in q["M01"]  # unlimited offers get no quota


def test_t2_quota_zero_total_need_gives_zero() -> None:
    q = compute_quotas(worked_offers(), {"M01": {"G01": 0}, "M02": {}})
    assert q["M01"][("S01", "G01")] == 0
    assert q["M02"][("S01", "G01")] == 0


def test_t2a_quota_replaces_availability() -> None:
    res = solve_standalone(WORKED_NEEDS[0], worked_offers(), {("S01", "G01"): 2}, SEED)
    s01 = sum(ln.packs for ln in res.lines if ln.supplier_id == "S01" and ln.ingredient_id == "G01")
    assert s01 <= 2
    assert res.cost_vnd == 914000
    assert all(ln.mode == "standalone" and ln.merchant_id == "M01" for ln in res.lines)


def test_t2_availability_after_nonparticipants() -> None:
    offers = worked_offers()
    bought = solve_standalone(MerchantNeed("M09", {"G01": 2000}), offers, {("S01", "G01"): 2}, SEED)
    after = availability_after(offers, [bought])
    used = sum(ln.packs for ln in bought.lines if ln.supplier_id == "S01")
    assert after[("S01", "G01")] == 6 - used
    assert after[("RETAIL", "G01")] is None


# ----------------------------------------------------------------------------- worked example
def test_br14_worked_example_savings_100k_and_60k() -> None:
    standalone, res = run_cycle(WORKED_NEEDS, worked_offers())
    assert standalone["M01"].cost_vnd == 914000
    assert standalone["M02"].cost_vnd == 716000
    assert res.status == "OPTIMAL"
    costs = {mc.merchant_id: mc for mc in res.merchant_costs}
    assert costs["M01"].group_cost_vnd == 814000
    assert costs["M02"].group_cost_vnd == 656000
    assert {m: c.saving_vnd for m, c in costs.items()} == {"M01": 100000, "M02": 60000}
    s01 = [ln for ln in res.lines if ln.supplier_id == "S01"]
    assert [(ln.tier_no, ln.packs, ln.price_per_pack_vnd) for ln in s01] == [(2, 6, 140000)]
    assert any("140.000đ/gói" in e and "160.000đ/gói" in e for e in res.explanations)


@pytest.mark.parametrize("seed", range(8))
def test_br14_no_merchant_pays_more_than_standalone(seed: int) -> None:
    merchants, offers = random_instance(seed)
    standalone, res = run_cycle(merchants, offers)
    assert res.status in ("OPTIMAL", "FEASIBLE")
    for mc in res.merchant_costs:
        assert mc.saving_vnd >= 0
        assert mc.standalone_cost_vnd == standalone[mc.merchant_id].cost_vnd


@pytest.mark.parametrize("seed", range(8))
def test_inv05_allocation_cost_equals_line_cost_and_needs_covered(seed: int) -> None:
    merchants, offers = random_instance(seed)
    _, res = run_cycle(merchants, offers)
    assert sum(a.cost_vnd for a in res.allocations) == sum(
        ln.packs * ln.price_per_pack_vnd for ln in res.lines
    )
    per_line: dict[tuple[str, str, int], int] = defaultdict(int)
    for a in res.allocations:
        per_line[(a.supplier_id, a.ingredient_id, a.tier_no)] += a.packs
    assert per_line == {(ln.supplier_id, ln.ingredient_id, ln.tier_no): ln.packs for ln in res.lines}
    got = received_units(res, offers)
    for m in merchants:
        for j, q in m.needs.items():
            assert got[(m.merchant_id, j)] >= q
    for mc in res.merchant_costs:  # group cost = allocated goods + delivery fees, all integers
        goods = sum(a.cost_vnd for a in res.allocations if a.merchant_id == mc.merchant_id)
        assert mc.group_cost_vnd == goods + mc.delivery_fee_vnd


@pytest.mark.parametrize("seed", range(8))
def test_inv05_finite_availability_respected(seed: int) -> None:
    merchants, offers = random_instance(seed)
    _, res = run_cycle(merchants, offers)
    avail = {(o.supplier_id, o.ingredient_id): o.available_packs for o in offers}
    total: dict[tuple[str, str], int] = defaultdict(int)
    for ln in res.lines:
        total[(ln.supplier_id, ln.ingredient_id)] += ln.packs
    for key, packs in total.items():
        cap = avail[key]
        assert cap is None or packs <= cap


def test_inv05_availability_after_nonparticipants_is_constraint_4() -> None:
    offers = worked_offers()
    outsider = MerchantNeed("M09", {"G01": 2000})  # does not join, buys its T2a solution
    everyone = [*WORKED_NEEDS, outsider]
    quotas = compute_quotas(offers, {m.merchant_id: m.needs for m in everyone})
    assert sum(q[("S01", "G01")] for q in quotas.values()) <= 6  # quotas cover non-participants too
    standalone = {m.merchant_id: solve_standalone(m, offers, quotas[m.merchant_id], SEED) for m in everyone}
    after = availability_after(offers, [standalone["M09"]])
    outsider_s01 = sum(ln.packs for ln in standalone["M09"].lines if ln.supplier_id == "S01")
    assert outsider_s01 >= 1 and after[("S01", "G01")] == 6 - outsider_s01
    res = solve_group(WORKED_NEEDS, offers, standalone, after, SEED)
    assert res.status in ("OPTIMAL", "FEASIBLE")
    group_s01 = sum(ln.packs for ln in res.lines if ln.supplier_id == "S01")
    assert group_s01 + outsider_s01 <= 6
    assert all(mc.saving_vnd >= 0 for mc in res.merchant_costs)


# ----------------------------------------------------------------------------- rounding / UB_sj
def rounding_offers() -> list[SupplierOfferIn]:
    return [
        offer("S01", "G01", 1000, None, 20000, [(1, 150000), (5, 110000)]),
        offer("RETAIL", "G01", 100, None, 0, [(1, 20000)]),
    ]


def test_t2_infinite_availability_rounding_case_is_feasible() -> None:
    """Each merchant needs 4 packs; alone each rounds up to 5 packs (tier 2). Concatenated = 10 packs
    > UB_sj = max(4 + 4, 5) = 8, yet the group problem is feasible and optimal at 8 packs."""
    merchants = [MerchantNeed("A", {"G01": 4000}), MerchantNeed("B", {"G01": 4000})]
    standalone, res = run_cycle(merchants, rounding_offers())
    assert standalone["A"].cost_vnd == standalone["B"].cost_vnd == 570000  # 5 × 110k + 20k fee
    assert res.status == "OPTIMAL"
    assert [(ln.tier_no, ln.packs) for ln in res.lines] == [(2, 8)]
    assert {mc.merchant_id: mc.group_cost_vnd for mc in res.merchant_costs} == {"A": 460000, "B": 460000}
    assert all(mc.saving_vnd == 110000 for mc in res.merchant_costs)


def test_t2_no_overbuy_for_perishable_shelf_life_le_2() -> None:
    merchants = [
        MerchantNeed("A", {"G01": 4000}, {"G01": 1}),
        MerchantNeed("B", {"G01": 4000}, {"G01": 2}),
    ]
    standalone, res = run_cycle(merchants, rounding_offers())
    # alone: rounding up to 5 packs to reach tier 2 is forbidden -> 4 packs at 150k + fee
    assert standalone["A"].cost_vnd == 620000
    assert sum(ln.packs for ln in standalone["A"].lines) == 4
    got = received_units(res, rounding_offers())
    for m in ("A", "B"):
        assert got[(m, "G01")] <= 4000 + 1000 - 1
    assert all(mc.saving_vnd >= 0 for mc in res.merchant_costs)


# ----------------------------------------------------------------------------- pass 2
def test_br14_second_pass_maximizes_minimum_saving() -> None:
    """A needs 4 packs, B 3; tier 2 starts at 8 packs, so one extra pack is bought. Both allocations
    cost 800k in total; giving the extra pack to A gives savings (100k, 150k) instead of (200k, 50k)."""
    offers = [offer("S01", "G01", 1000, None, 0, [(1, 150000), (8, 100000)])]
    merchants = [MerchantNeed("A", {"G01": 4000}), MerchantNeed("B", {"G01": 3000})]
    standalone, res = run_cycle(merchants, offers)
    assert (standalone["A"].cost_vnd, standalone["B"].cost_vnd) == (600000, 450000)
    alloc = {a.merchant_id: a.packs for a in res.allocations}
    assert alloc == {"A": 5, "B": 3}
    assert {mc.merchant_id: mc.saving_vnd for mc in res.merchant_costs} == {"A": 100000, "B": 150000}
    assert sum(mc.group_cost_vnd for mc in res.merchant_costs) == 800000


# ----------------------------------------------------------------------------- fallback / determinism
def test_t2_fallback_standalone_on_wall_clock_timeout() -> None:
    standalone, res = run_cycle(WORKED_NEEDS, worked_offers(), wall_time_s=0.0)
    assert res.status == STATUS_FALLBACK
    assert res.meta.fallback_used and res.meta.status == "fallback"
    assert res.meta.solver_status == "TIMEOUT_WALL"
    for mc in res.merchant_costs:
        assert mc.group_cost_vnd == mc.standalone_cost_vnd == standalone[mc.merchant_id].cost_vnd
        assert mc.saving_vnd == 0
    assert all(ln.mode == "standalone" for ln in res.lines)
    assert sum(a.cost_vnd for a in res.allocations) == sum(
        ln.packs * ln.price_per_pack_vnd for ln in res.lines
    )


def test_t2_fallback_standalone_when_solver_fails() -> None:
    offers = worked_offers()
    standalone, _ = run_cycle(WORKED_NEEDS, offers)
    # corrupt C_m below anything achievable: the fairness cut makes the model infeasible
    broken = {
        m: StandaloneResult(r.merchant_id, 1000, r.lines, r.meta) if m == "M01" else r
        for m, r in standalone.items()
    }
    res = solve_group(WORKED_NEEDS, offers, broken, {}, SEED)
    assert res.status == STATUS_FALLBACK
    assert res.meta.solver_status == "INFEASIBLE"


def test_t2a_greedy_fallback_on_wall_clock_timeout() -> None:
    res = solve_standalone(WORKED_NEEDS[0], worked_offers(), {("S01", "G01"): 2}, SEED, wall_time_s=0.0)
    assert res.meta.fallback_used and res.meta.solver_status == "TIMEOUT_WALL"
    assert res.cost_vnd >= 914000  # never better than the optimum
    pack = {(o.supplier_id, o.ingredient_id): o.pack_size for o in worked_offers()}
    for j, q in WORKED_NEEDS[0].needs.items():
        assert sum(ln.packs * pack[(ln.supplier_id, j)] for ln in res.lines if ln.ingredient_id == j) >= q


def test_inv12_group_buy_is_deterministic() -> None:
    merchants, offers = random_instance(3)
    _, r1 = run_cycle(merchants, offers)
    _, r2 = run_cycle(merchants, offers)
    assert (r1.status, r1.lines, r1.allocations, r1.merchant_costs, r1.explanations) == (
        r2.status,
        r2.lines,
        r2.allocations,
        r2.merchant_costs,
        r2.explanations,
    )


def test_t2_missing_standalone_result_is_rejected() -> None:
    with pytest.raises(ValueError):
        solve_group(WORKED_NEEDS, worked_offers(), {}, {}, SEED)


def test_t2_merchant_with_no_need_pays_nothing() -> None:
    merchants = [*WORKED_NEEDS, MerchantNeed("M03", {"G01": 0})]
    _, res = run_cycle(merchants, worked_offers())
    costs = {mc.merchant_id: mc for mc in res.merchant_costs}
    assert costs["M03"].group_cost_vnd == costs["M03"].standalone_cost_vnd == 0
    assert all(a.merchant_id != "M03" for a in res.allocations)
