"""T6 — golden-hour combos for N people with a total budget B (SYSTEM_DESIGN §7.9, BR-22).

Candidates: the top-10 offers by S (after G1's hard filters). A combo is a quantity vector q over
offers of **one** merchant (one pickup, BR-22) with Σq = N, q_i ≤ qty_remaining_i, Σ g_i·q_i ≤ B.
Objective: max Σ S_i·q_i; ties (6 decimals) → lower total price → smaller merchant_id → smaller
(item_id, q) vector. Exhaustive enumeration with exact branch-and-bound (N ≤ 10, ≤ 10 offers).
Returns the best combo of up to 3 different merchants.
"""

from __future__ import annotations

import time
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass

from app.ai._cpsat import EXHAUSTIVE_VERSION, SCORE_SCALE, fmt_vnd, make_meta, micro
from app.ai.types import Combo, ComboLine, ComboOut, Scored

TOP_K = 10
MAX_COMBOS = 3

Vector = tuple[tuple[str, int, str], ...]  # ((item_id, q, candidate_id), …) for q > 0


@dataclass(frozen=True)
class _Best:
    merchant_id: str
    score: int  # Σ S·q in millionths
    total: int
    vector: Vector
    quantities: tuple[int, ...]

    def rank_key(self) -> tuple[int, int, str, Vector]:
        return (-self.score, self.total, self.merchant_id, self.vector)


def _best_for_merchant(
    merchant_id: str, cands: Sequence[Scored], people: int, budget: int | None
) -> _Best | None:
    n = len(cands)
    s_int = [micro(c.score) for c in cands]
    price = [c.candidate.price_vnd for c in cands]
    cap = [min(c.candidate.available, people) for c in cands]
    suffix_max_score = [0] * (n + 1)
    suffix_min_price = [0] * (n + 1)
    suffix_cap = [0] * (n + 1)
    for i in range(n - 1, -1, -1):
        suffix_max_score[i] = max(s_int[i], suffix_max_score[i + 1]) if i < n - 1 else s_int[i]
        suffix_min_price[i] = min(price[i], suffix_min_price[i + 1]) if i < n - 1 else price[i]
        suffix_cap[i] = cap[i] + suffix_cap[i + 1]

    best: _Best | None = None
    q = [0] * n

    def visit(i: int, remaining: int, score: int, cost: int) -> None:
        nonlocal best
        if budget is not None and cost > budget:
            return
        if remaining == 0:
            vector: Vector = tuple(
                (cands[k].candidate.item_id, q[k], cands[k].candidate.candidate_id) for k in range(n) if q[k]
            )
            cand = _Best(merchant_id, score, cost, vector, tuple(q))
            if best is None or cand.rank_key() < best.rank_key():
                best = cand
            return
        if i == n or suffix_cap[i] < remaining:
            return
        if budget is not None and cost + remaining * suffix_min_price[i] > budget:
            return
        if best is not None and score + remaining * suffix_max_score[i] < best.score:
            return  # strict: equal scores must still be compared on the tie-breaks
        for qi in range(min(cap[i], remaining), -1, -1):
            q[i] = qi
            visit(i + 1, remaining - qi, score + qi * s_int[i], cost + qi * price[i])
        q[i] = 0

    visit(0, people, 0, 0)
    return best


def _no_match_reason(top: Sequence[Scored], people: int, budget: int | None) -> str:
    if not top:
        return "no_match: không có ưu đãi giờ vàng phù hợp"
    by_merchant: dict[str, list[Scored]] = defaultdict(list)
    for sc in top:
        by_merchant[sc.candidate.merchant_id].append(sc)
    cheapest: list[int] = []
    for cands in by_merchant.values():
        if sum(c.candidate.available for c in cands) < people:
            continue
        left, cost = people, 0
        for c in sorted(cands, key=lambda c: c.candidate.price_vnd):
            take = min(left, c.candidate.available)
            cost += take * c.candidate.price_vnd
            left -= take
        cheapest.append(cost)
    if not cheapest:
        return f"no_match: không quán nào còn đủ {people} suất (combo phải cùng một quán)"
    assert budget is not None
    return f"no_match: ngân sách {fmt_vnd(budget)} không đủ cho {people} suất (thấp nhất {fmt_vnd(min(cheapest))})"


def best_combos(scored: list[Scored], people: int, budget_total: int | None) -> ComboOut:
    start = time.perf_counter()
    if people < 1:
        raise ValueError("people must be >= 1")
    pool = [s for s in scored if s.candidate.available >= 1]
    top = sorted(pool, key=lambda s: (-micro(s.score), s.candidate.candidate_id))[:TOP_K]
    by_merchant: dict[str, list[Scored]] = defaultdict(list)
    for sc in top:
        by_merchant[sc.candidate.merchant_id].append(sc)

    bests: list[tuple[_Best, list[Scored]]] = []
    for merchant_id in sorted(by_merchant):
        cands = sorted(
            by_merchant[merchant_id], key=lambda s: (s.candidate.item_id, s.candidate.candidate_id)
        )
        best = _best_for_merchant(merchant_id, cands, people, budget_total)
        if best is not None:
            bests.append((best, cands))
    bests.sort(key=lambda bc: bc[0].rank_key())

    combos: list[Combo] = []
    for best, cands in bests[:MAX_COMBOS]:
        lines = tuple(
            ComboLine(c.candidate.candidate_id, c.candidate.item_id, qty, c.candidate.price_vnd)
            for c, qty in zip(cands, best.quantities, strict=True)
            if qty
        )
        saving = sum(
            (c.candidate.list_price_vnd - c.candidate.price_vnd) * qty
            for c, qty in zip(cands, best.quantities, strict=True)
        )
        combos.append(Combo(best.merchant_id, lines, best.total, round(best.score / SCORE_SCALE, 6), saving))

    notes = () if combos else (_no_match_reason(top, people, budget_total),)
    meta = make_meta("T6", start, model_version=EXHAUSTIVE_VERSION, solver_status="OPTIMAL", notes=notes)
    return ComboOut(tuple(combos), meta)
