"""T2a / T2 — standalone purchase and group buy (SYSTEM_DESIGN §7.6, BR-14, INV-05).

Model (integers only, so merchant costs add up exactly to what suppliers are paid):

* ``a[m, (s, j), k]`` packs of offer (s, j) bought at tier k and allocated to merchant m,
* ``z[(s, j), k]`` tier selection (all-units discount: the whole quantity is priced at one tier),
* ``y[m, s]`` supplier s delivers to merchant m (one delivery fee per drop),
* ``Cost_m = Σ price·a + Σ fee·y`` and, in the group problem, the fairness cut ``Cost_m ≤ C_m``.

T2 is solved twice: (1) min Σ Cost_m, (2) with Σ Cost_m ≤ C* maximise the smallest saving.
Every solve is deterministic (1 worker, fixed seed, deterministic time); a wall-clock timeout or a
solver failure falls back to everyone buying their standalone (T2a) solution.
"""

from __future__ import annotations

import math
import time
from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from itertools import pairwise

from ortools.sat.python import cp_model

from app.ai._cpsat import (
    DET_T2_PASS1,
    DET_T2_PASS2,
    DET_T2A,
    WALL_TIME_S,
    Deadline,
    SolveOutcome,
    fmt_vnd,
    make_meta,
    solve_model,
)
from app.ai.types import (
    AllocationOut,
    GroupBuyResult,
    MerchantCostOut,
    MerchantNeed,
    PriceTier,
    PurchaseLineOut,
    StandaloneResult,
    SupplierOfferIn,
)

OfferKey = tuple[str, str]  # (supplier_id, ingredient_id)
AllocKey = tuple[str, OfferKey, int]  # (merchant_id, offer, tier index)

PERISHABLE_MAX_SHELF_DAYS = 2  # no-overbuy rule (§7.6)
STATUS_FALLBACK = "FALLBACK_STANDALONE"
T2_LINEARIZATION = 2  # LP cuts: closes the all-units tier gap quickly (see _cpsat.solve_model)


# ============================================================================ quotas / availability
def compute_quotas(
    offers: Sequence[SupplierOfferIn], needs: Mapping[str, Mapping[str, int]]
) -> dict[str, dict[OfferKey, int]]:
    """Pre-split every finite offer among **all** merchants of the cluster with a need for its
    ingredient (participants or not): ``quota = ⌊avail × need_m / Σ need⌋`` (so Σ quota ≤ avail),
    0 for everybody when Σ need = 0. ``needs``: merchant_id -> ingredient_id -> base units
    (need_confirmed for participants, need_recommended / need_min otherwise — caller's choice).

    Returns merchant_id -> (supplier_id, ingredient_id) -> packs, for finite offers only."""
    out: dict[str, dict[OfferKey, int]] = {m: {} for m in sorted(needs)}
    for offer in sorted(offers, key=lambda o: (o.supplier_id, o.ingredient_id)):
        if offer.available_packs is None:
            continue
        key = (offer.supplier_id, offer.ingredient_id)
        total = sum(max(0, needs[m].get(offer.ingredient_id, 0)) for m in out)
        for m, quotas in out.items():
            need = max(0, needs[m].get(offer.ingredient_id, 0))
            quotas[key] = (offer.available_packs * need) // total if total > 0 else 0
    return out


def availability_after(
    offers: Sequence[SupplierOfferIn], nonparticipant_purchases: Iterable[StandaloneResult]
) -> dict[OfferKey, int | None]:
    """Right-hand side of constraint (4): ``avail_sj`` minus what non-participants buy (T2a)."""
    bought: dict[OfferKey, int] = defaultdict(int)
    for result in nonparticipant_purchases:
        for line in result.lines:
            bought[(line.supplier_id, line.ingredient_id)] += line.packs
    out: dict[OfferKey, int | None] = {}
    for offer in offers:
        key = (offer.supplier_id, offer.ingredient_id)
        out[key] = None if offer.available_packs is None else max(0, offer.available_packs - bought[key])
    return out


# ============================================================================ catalog
@dataclass(frozen=True)
class _Catalog:
    offers: dict[OfferKey, SupplierOfferIn]
    tiers: dict[OfferKey, tuple[PriceTier, ...]]  # sorted by tier_no
    fees: dict[str, int]  # delivery fee per drop, per supplier
    by_ingredient: dict[str, tuple[OfferKey, ...]]

    def price(self, key: OfferKey, tier_idx: int) -> int:
        return self.tiers[key][tier_idx].price_per_pack_vnd

    def tier_index(self, key: OfferKey, tier_no: int) -> int | None:
        for idx, tier in enumerate(self.tiers[key]):
            if tier.tier_no == tier_no:
                return idx
        return None


def _catalog(offers: Sequence[SupplierOfferIn]) -> _Catalog:
    by_key: dict[OfferKey, SupplierOfferIn] = {}
    tiers: dict[OfferKey, tuple[PriceTier, ...]] = {}
    fees: dict[str, int] = {}
    by_ing: dict[str, list[OfferKey]] = defaultdict(list)
    for offer in sorted(offers, key=lambda o: (o.supplier_id, o.ingredient_id)):
        key = (offer.supplier_id, offer.ingredient_id)
        if key in by_key:
            raise ValueError(f"duplicate offer {key}")
        if offer.pack_size <= 0:
            raise ValueError(f"offer {key}: pack_size must be > 0")
        if offer.available_packs is not None and offer.available_packs < 0:
            raise ValueError(f"offer {key}: available_packs must be >= 0")
        if offer.delivery_fee_per_drop_vnd < 0:
            raise ValueError(f"offer {key}: negative delivery fee")
        ordered = tuple(sorted(offer.tiers, key=lambda t: t.tier_no))
        if not ordered:
            raise ValueError(f"offer {key}: no price tier")
        for prev, cur in pairwise(ordered):
            if cur.min_packs <= prev.min_packs:
                raise ValueError(f"offer {key}: tier minimums must increase")
        if any(t.min_packs < 0 or t.price_per_pack_vnd < 0 for t in ordered):
            raise ValueError(f"offer {key}: negative tier data")
        by_key[key] = offer
        tiers[key] = ordered
        # one fee per supplier drop; offers of a supplier should agree, keep the highest (conservative)
        fees[offer.supplier_id] = max(fees.get(offer.supplier_id, 0), offer.delivery_fee_per_drop_vnd)
        by_ing[offer.ingredient_id].append(key)
    return _Catalog(by_key, tiers, fees, {j: tuple(keys) for j, keys in by_ing.items()})


def _positive_needs(merchants: Sequence[MerchantNeed]) -> dict[str, dict[str, int]]:
    out: dict[str, dict[str, int]] = {}
    for m in sorted(merchants, key=lambda x: x.merchant_id):
        if m.merchant_id in out:
            raise ValueError(f"duplicate merchant {m.merchant_id}")
        if any(q < 0 for q in m.needs.values()):
            raise ValueError(f"merchant {m.merchant_id}: negative need")
        out[m.merchant_id] = {j: q for j, q in sorted(m.needs.items()) if q > 0}
    return out


def _is_perishable(merchant: MerchantNeed, ingredient_id: str) -> bool:
    shelf = merchant.shelf_life_days.get(ingredient_id)
    return shelf is not None and shelf <= PERISHABLE_MAX_SHELF_DAYS


# ============================================================================ CP-SAT model
@dataclass
class _Built:
    model: cp_model.CpModel
    alloc: dict[AllocKey, cp_model.IntVar]
    alloc_hi: dict[AllocKey, int]
    deliver: dict[tuple[str, str], cp_model.IntVar]
    cost: dict[str, cp_model.LinearExpr]
    total: cp_model.LinearExpr


def _wsum(variables: Sequence[cp_model.LinearExprT], coefs: Sequence[int]) -> cp_model.LinearExpr:
    return cp_model.LinearExpr.weighted_sum(list(variables), list(coefs))


def _build(
    cat: _Catalog,
    merchants: Sequence[MerchantNeed],
    caps: Mapping[OfferKey, int | None],
    fair: Mapping[str, int] | None,
) -> _Built:
    """Constraints (1)–(6) of §7.6, plus (7) when ``fair`` is given, plus the no-overbuy rule."""
    model = cp_model.CpModel()
    needs = _positive_needs(merchants)
    by_id = {m.merchant_id: m for m in merchants}
    for j in sorted({j for nm in needs.values() for j in nm}):
        if j not in cat.by_ingredient:
            raise ValueError(f"no supplier offer for ingredient {j} (RETAIL offer missing?)")

    alloc: dict[AllocKey, cp_model.IntVar] = {}
    alloc_hi: dict[AllocKey, int] = {}
    deliver: dict[tuple[str, str], cp_model.IntVar] = {}
    ub_of: dict[OfferKey, int] = {}

    def y(m: str, s: str) -> cp_model.IntVar:
        if (m, s) not in deliver:
            deliver[(m, s)] = model.new_bool_var(f"y[{m},{s}]")
        return deliver[(m, s)]

    for key, offer in cat.offers.items():
        s, j = key
        ms = [m for m in needs if j in needs[m]]
        cap = caps.get(key, offer.available_packs)
        if not ms or (cap is not None and cap <= 0):
            continue
        tiers = cat.tiers[key]
        if cap is not None:
            ub = cap
        else:  # UB_sj = max(Σ_m ⌈need/pack⌉, min_K): enough for everyone and the last tier
            ub = max(sum(math.ceil(needs[m][j] / offer.pack_size) for m in ms), tiers[-1].min_packs)
        ub_of[key] = ub
        z_list: list[cp_model.IntVar] = []
        offer_vars: list[cp_model.IntVar] = []
        for t, tier in enumerate(tiers):
            lo = tier.min_packs
            hi = min(tiers[t + 1].min_packs - 1, ub) if t + 1 < len(tiers) else ub
            if lo > hi:
                continue
            z = model.new_bool_var(f"z[{s},{j},{t}]")
            tier_vars: list[cp_model.IntVar] = []
            for m in ms:
                a = model.new_int_var(0, hi, f"a[{m},{s},{j},{t}]")
                alloc[(m, key, t)] = a
                alloc_hi[(m, key, t)] = hi
                model.add(a <= hi * y(m, s))  # (5) delivery drop
                tier_vars.append(a)
            n = _wsum(tier_vars, [1] * len(tier_vars))
            model.add(n >= lo * z)  # (3) tier range
            model.add(n <= hi * z)
            z_list.append(z)
            offer_vars.extend(tier_vars)
        if z_list:
            model.add_at_most_one(z_list)  # (2) one tier
        if cap is not None and offer_vars:
            model.add(_wsum(offer_vars, [1] * len(offer_vars)) <= cap)  # (4) availability / quota

    for m, nm in needs.items():
        for j, q in nm.items():
            terms: list[cp_model.IntVar] = []
            coefs: list[int] = []
            per_offer: dict[OfferKey, list[cp_model.IntVar]] = defaultdict(list)
            for key in cat.by_ingredient[j]:
                for t in range(len(cat.tiers[key])):
                    var = alloc.get((m, key, t))
                    if var is not None:
                        terms.append(var)
                        coefs.append(cat.offers[key].pack_size)
                        per_offer[key].append(var)
            if not terms:
                model.add(False)  # nothing can cover this need -> infeasible
                continue
            received = _wsum(terms, coefs)
            model.add(received >= q)  # (1) cover the need
            if _is_perishable(by_id[m], j):
                # at most need + pack_sj − 1 base units for every supplier actually used (pack rounding)
                for key, vars_ in per_offer.items():
                    used = model.new_bool_var(f"u[{m},{key[0]},{j}]")
                    for var in vars_:
                        model.add(var <= ub_of[key] * used)
                    model.add(received <= q + cat.offers[key].pack_size - 1).only_enforce_if(used)

    cost: dict[str, cp_model.LinearExpr] = {}
    for m in needs:
        cvars: list[cp_model.IntVar] = []
        ccoefs: list[int] = []
        for (mm, key, t), var in alloc.items():
            if mm == m:
                cvars.append(var)
                ccoefs.append(cat.price(key, t))
        for (mm, s), var in deliver.items():
            if mm == m:
                cvars.append(var)
                ccoefs.append(cat.fees[s])
        if not cvars:
            continue
        cost[m] = _wsum(cvars, ccoefs)  # (6)
        if fair is not None:
            model.add(cost[m] <= fair[m])  # (7) BR-14
    costs = list(cost.values())
    total = _wsum(costs, [1] * len(costs))
    return _Built(model, alloc, alloc_hi, deliver, cost, total)


def _add_hint(built: _Built, values: Mapping[AllocKey, int]) -> None:
    used: set[tuple[str, str]] = set()
    for key, var in built.alloc.items():
        v = min(max(0, values.get(key, 0)), built.alloc_hi[key])
        built.model.add_hint(var, v)
        if v > 0:
            used.add((key[0], key[1][0]))
    for ms, var in built.deliver.items():
        built.model.add_hint(var, 1 if ms in used else 0)


def _extract(built: _Built, outcome: SolveOutcome) -> dict[AllocKey, int]:
    out: dict[AllocKey, int] = {}
    for key, var in built.alloc.items():
        v = outcome.value(var)
        if v > 0:
            out[key] = v
    return out


def _merchant_costs(cat: _Catalog, values: Mapping[AllocKey, int]) -> dict[str, tuple[int, int]]:
    """merchant -> (goods cost, delivery fees), recomputed from the allocation itself."""
    goods: dict[str, int] = defaultdict(int)
    suppliers: dict[str, set[str]] = defaultdict(set)
    for (m, key, t), packs in values.items():
        goods[m] += packs * cat.price(key, t)
        suppliers[m].add(key[0])
    return {m: (goods[m], sum(cat.fees[s] for s in suppliers[m])) for m in goods}


# ============================================================================ T2a
def solve_standalone(
    merchant: MerchantNeed,
    offers: list[SupplierOfferIn],
    quotas: dict[tuple[str, str], int] | None,
    seed: int,
    *,
    wall_time_s: float = WALL_TIME_S,
) -> StandaloneResult:
    """T2a: cheapest purchase of one merchant alone. ``quotas`` replaces ``avail_sj`` in (4) for the
    offers it lists; offers absent from it keep their own ``available_packs``."""
    start = time.perf_counter()
    cat = _catalog(offers)
    caps: dict[OfferKey, int | None] = {
        key: (quotas[key] if quotas is not None and key in quotas else o.available_packs)
        for key, o in cat.offers.items()
    }
    mid = merchant.merchant_id
    if not _positive_needs([merchant])[mid]:
        return StandaloneResult(mid, 0, (), make_meta("T2a", start, solver_status="OPTIMAL"))

    built = _build(cat, [merchant], caps, None)
    built.model.minimize(built.total)
    outcome = solve_model(
        built.model,
        seed=seed,
        det_time=DET_T2A,
        deadline=Deadline(wall_time_s),
        linearization_level=T2_LINEARIZATION,
    )
    if outcome.has_solution:
        values = _extract(built, outcome)
        meta = make_meta("T2a", start, solver_status=outcome.status)
    else:
        greedy = _greedy_standalone(cat, merchant, caps)
        if greedy is None:
            raise ValueError(f"merchant {mid}: no feasible standalone purchase ({outcome.status})")
        values = greedy
        meta = make_meta(
            "T2a",
            start,
            status="fallback",
            fallback_used=True,
            solver_status=outcome.status,
            notes=("greedy single-offer purchase per ingredient",),
        )
    goods, fees = _merchant_costs(cat, values).get(mid, (0, 0))
    lines = tuple(
        PurchaseLineOut(
            mode="standalone",
            merchant_id=mid,
            supplier_id=key[0],
            ingredient_id=key[1],
            tier_no=cat.tiers[key][t].tier_no,
            packs=packs,
            price_per_pack_vnd=cat.price(key, t),
        )
        for (_, key, t), packs in sorted(values.items())
    )
    return StandaloneResult(mid, goods + fees, lines, meta)


def _greedy_standalone(
    cat: _Catalog, merchant: MerchantNeed, caps: Mapping[OfferKey, int | None]
) -> dict[AllocKey, int] | None:
    """Deterministic fallback of T2a: per ingredient, the cheapest single offer covering the need."""
    mid = merchant.merchant_id
    values: dict[AllocKey, int] = {}
    used_suppliers: set[str] = set()
    for j, need in _positive_needs([merchant])[mid].items():
        best: tuple[int, OfferKey, int, int] | None = None
        for key in cat.by_ingredient.get(j, ()):
            offer = cat.offers[key]
            cap = caps.get(key, offer.available_packs)
            base = math.ceil(need / offer.pack_size)
            tiers = cat.tiers[key]
            for tier in tiers:
                n = max(base, tier.min_packs)
                if cap is not None and n > cap:
                    continue
                if _is_perishable(merchant, j) and n * offer.pack_size > need + offer.pack_size - 1:
                    continue
                t = max(i for i, tt in enumerate(tiers) if tt.min_packs <= n)
                fee = 0 if key[0] in used_suppliers else cat.fees[key[0]]
                cand = (n * tiers[t].price_per_pack_vnd + fee, key, t, n)
                if best is None or cand < best:
                    best = cand
        if best is None:
            return None
        _, key, t, n = best
        values[(mid, key, t)] = n
        used_suppliers.add(key[0])
    return values


# ============================================================================ T2
def solve_group(
    participants: list[MerchantNeed],
    offers: list[SupplierOfferIn],
    standalone: dict[str, StandaloneResult],
    avail_after_nonparticipants: dict[tuple[str, str], int | None],
    seed: int,
    *,
    wall_time_s: float = WALL_TIME_S,
) -> GroupBuyResult:
    """T2: group buy of the participating merchants, never more expensive than standalone (BR-14).
    ``avail_after_nonparticipants``: RHS of (4) per offer; offers absent use ``available_packs``."""
    start = time.perf_counter()
    deadline = Deadline(wall_time_s)
    cat = _catalog(offers)
    merchants = sorted(participants, key=lambda m: m.merchant_id)
    needs = _positive_needs(merchants)
    missing = [m for m in needs if m not in standalone]
    if missing:
        raise ValueError(f"standalone (T2a) result missing for {missing}")
    fair = {m: standalone[m].cost_vnd for m in needs}
    caps: dict[OfferKey, int | None] = {
        key: avail_after_nonparticipants.get(key, o.available_packs) for key, o in cat.offers.items()
    }
    if not any(needs.values()):
        costs = tuple(MerchantCostOut(m, 0, fair[m], 0) for m in needs)
        meta = make_meta("T2", start, solver_status="OPTIMAL")
        return GroupBuyResult("OPTIMAL", (), (), costs, (), meta)

    hint = _standalone_values(cat, merchants, standalone)

    built1 = _build(cat, merchants, caps, fair)
    built1.model.minimize(built1.total)
    _add_hint(built1, hint)
    out1 = solve_model(
        built1.model,
        seed=seed,
        det_time=DET_T2_PASS1,
        deadline=deadline,
        linearization_level=T2_LINEARIZATION,
    )
    if not out1.has_solution:
        return _fallback(merchants, standalone, out1.status, start)
    values = _extract(built1, out1)
    c_star = out1.value(built1.total)
    notes: list[str] = [f"pass1 {out1.status} total={c_star}"]

    # pass 2: same total, maximise the smallest saving min_m (C_m − Cost_m)
    built2 = _build(cat, merchants, caps, fair)
    built2.model.add(built2.total <= c_star)
    min_saving = built2.model.new_int_var(0, max(fair.values()), "min_saving")
    for m, expr in built2.cost.items():
        if fair[m] > 0:
            built2.model.add(min_saving <= fair[m] - expr)
    built2.model.maximize(min_saving)
    _add_hint(built2, values)
    out2 = solve_model(
        built2.model,
        seed=seed,
        det_time=DET_T2_PASS2,
        deadline=deadline,
        linearization_level=T2_LINEARIZATION,
    )
    if out2.status == "OPTIMAL":
        values = _extract(built2, out2)
        notes.append(f"pass2 OPTIMAL min_saving={out2.value(min_saving)}")
    else:
        notes.append(f"pass2 {out2.status}: kept pass-1 solution")

    result = _group_result(cat, merchants, standalone, values, out1.status, start, notes)
    problems = _check_invariants(cat, merchants, caps, result)
    if problems:
        return _fallback(merchants, standalone, "INVARIANT_VIOLATION", start, problems)
    return result


def _standalone_values(
    cat: _Catalog, merchants: Sequence[MerchantNeed], standalone: Mapping[str, StandaloneResult]
) -> dict[AllocKey, int]:
    """The standalone solutions mapped onto the group variables (used as a solver hint)."""
    out: dict[AllocKey, int] = defaultdict(int)
    for m in merchants:
        res = standalone.get(m.merchant_id)
        if res is None:
            continue
        for line in res.lines:
            key = (line.supplier_id, line.ingredient_id)
            if key not in cat.offers:
                continue
            t = cat.tier_index(key, line.tier_no)
            if t is not None:
                out[(m.merchant_id, key, t)] += line.packs
    return dict(out)


def _group_result(
    cat: _Catalog,
    merchants: Sequence[MerchantNeed],
    standalone: Mapping[str, StandaloneResult],
    values: Mapping[AllocKey, int],
    status: str,
    start: float,
    notes: Sequence[str],
) -> GroupBuyResult:
    per_line: dict[tuple[OfferKey, int], int] = defaultdict(int)
    for (_, key, t), packs in values.items():
        per_line[(key, t)] += packs
    lines = tuple(
        PurchaseLineOut(
            mode="group",
            merchant_id=None,
            supplier_id=key[0],
            ingredient_id=key[1],
            tier_no=cat.tiers[key][t].tier_no,
            packs=packs,
            price_per_pack_vnd=cat.price(key, t),
        )
        for (key, t), packs in sorted(per_line.items())
    )
    allocations = tuple(
        AllocationOut(
            merchant_id=m,
            supplier_id=key[0],
            ingredient_id=key[1],
            tier_no=cat.tiers[key][t].tier_no,
            packs=packs,
            cost_vnd=packs * cat.price(key, t),
        )
        for (m, key, t), packs in sorted(values.items())
    )
    costs = _merchant_costs(cat, values)
    merchant_costs = tuple(
        MerchantCostOut(
            merchant_id=m.merchant_id,
            group_cost_vnd=sum(costs.get(m.merchant_id, (0, 0))),
            standalone_cost_vnd=standalone[m.merchant_id].cost_vnd,
            delivery_fee_vnd=costs.get(m.merchant_id, (0, 0))[1],
        )
        for m in merchants
    )
    explanations = _explanations(cat, merchants, standalone, lines, merchant_costs)
    meta = make_meta("T2", start, solver_status=status, notes=notes)
    return GroupBuyResult(status, lines, allocations, merchant_costs, explanations, meta)


def _explanations(
    cat: _Catalog,
    merchants: Sequence[MerchantNeed],
    standalone: Mapping[str, StandaloneResult],
    lines: Sequence[PurchaseLineOut],
    merchant_costs: Sequence[MerchantCostOut],
) -> tuple[str, ...]:
    """Template sentences built only from numbers (BR-21)."""
    ref_price: dict[OfferKey, int] = {}
    for m in merchants:
        for sl in standalone[m.merchant_id].lines:
            key = (sl.supplier_id, sl.ingredient_id)
            ref_price[key] = max(ref_price.get(key, 0), sl.price_per_pack_vnd)
    out: list[str] = []
    for line in lines:
        key = (line.supplier_id, line.ingredient_id)
        if key in ref_price:
            ref, ref_text = ref_price[key], "khi mua riêng"
        else:
            ref, ref_text = cat.tiers[key][0].price_per_pack_vnd, "ở bậc 1"
        if line.price_per_pack_vnd < ref:
            out.append(
                f"{line.ingredient_id}: gom {line.packs} gói của {line.supplier_id} đạt bậc {line.tier_no} "
                f"({fmt_vnd(line.price_per_pack_vnd)}/gói) thay vì {fmt_vnd(ref)}/gói {ref_text}"
            )
    for mc in merchant_costs:
        out.append(
            f"Quán {mc.merchant_id}: gom đơn {fmt_vnd(mc.group_cost_vnd)} (gồm phí giao "
            f"{fmt_vnd(mc.delivery_fee_vnd)}) so với mua riêng {fmt_vnd(mc.standalone_cost_vnd)}, "
            f"tiết kiệm {fmt_vnd(mc.saving_vnd)}"
        )
    return tuple(out)


def _check_invariants(
    cat: _Catalog,
    merchants: Sequence[MerchantNeed],
    caps: Mapping[OfferKey, int | None],
    result: GroupBuyResult,
) -> list[str]:
    """INV-05 + coverage + tier ranges, re-checked on the extracted numbers."""
    problems: list[str] = []
    for mc in result.merchant_costs:
        if mc.saving_vnd < 0:
            problems.append(f"negative saving for {mc.merchant_id}")
    line_total = sum(ln.packs * ln.price_per_pack_vnd for ln in result.lines)
    if line_total != sum(a.cost_vnd for a in result.allocations):
        problems.append("allocation cost != line cost")
    packs_per_offer: dict[OfferKey, int] = defaultdict(int)
    for ln in result.lines:
        key = (ln.supplier_id, ln.ingredient_id)
        packs_per_offer[key] += ln.packs
        tiers = cat.tiers[key]
        t = cat.tier_index(key, ln.tier_no)
        assert t is not None
        upper = tiers[t + 1].min_packs - 1 if t + 1 < len(tiers) else None
        if ln.packs < tiers[t].min_packs or (upper is not None and ln.packs > upper):
            problems.append(f"tier range violated for {key}")
    for key, packs in packs_per_offer.items():
        cap = caps.get(key)
        if cap is not None and packs > cap:
            problems.append(f"availability exceeded for {key}")
    received: dict[tuple[str, str], int] = defaultdict(int)
    for a in result.allocations:
        received[(a.merchant_id, a.ingredient_id)] += (
            a.packs * cat.offers[(a.supplier_id, a.ingredient_id)].pack_size
        )
    for m in merchants:
        for j, q in m.needs.items():
            if q > 0 and received[(m.merchant_id, j)] < q:
                problems.append(f"need not covered for {m.merchant_id}/{j}")
    return problems


def _fallback(
    merchants: Sequence[MerchantNeed],
    standalone: Mapping[str, StandaloneResult],
    reason: str,
    start: float,
    problems: Sequence[str] = (),
) -> GroupBuyResult:
    """Everyone buys their T2a solution (always valid: within quotas, Σ quota ≤ avail)."""
    lines: list[PurchaseLineOut] = []
    allocations: list[AllocationOut] = []
    costs: list[MerchantCostOut] = []
    for m in merchants:
        res = standalone[m.merchant_id]
        goods = 0
        for ln in res.lines:
            lines.append(ln)
            cost = ln.packs * ln.price_per_pack_vnd
            goods += cost
            allocations.append(
                AllocationOut(m.merchant_id, ln.supplier_id, ln.ingredient_id, ln.tier_no, ln.packs, cost)
            )
        costs.append(MerchantCostOut(m.merchant_id, res.cost_vnd, res.cost_vnd, res.cost_vnd - goods))
    explanation = (
        f"Không giải được bài toán gom đơn ({reason}); mỗi quán mua riêng theo phương án đã tính, "
        "không quán nào trả nhiều hơn mua riêng"
    )
    meta = make_meta(
        "T2",
        start,
        status="fallback",
        fallback_used=True,
        solver_status=reason,
        notes=tuple(problems),
    )
    return GroupBuyResult(
        STATUS_FALLBACK, tuple(lines), tuple(allocations), tuple(costs), (explanation,), meta
    )
