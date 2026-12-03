"""T6 golden-hour combos (SYSTEM_DESIGN §7.9, BR-22)."""

from __future__ import annotations

import itertools

import numpy as np
import pytest

from app.ai.combo import best_combos
from app.ai.types import Candidate, Scored


def offer(
    cid: str, merchant: str, price: int, score: float, available: int = 5, item: str | None = None
) -> Scored:
    cand = Candidate(
        candidate_id=cid, item_id=item or f"item_{cid}", merchant_id=merchant, name=cid, description="",
        tags=(), category="com", is_spicy=False, is_vegetarian=False, allergens=(),
        list_price_vnd=price + 10000, price_vnd=price, available=available, walk_distance_m=200,
    )  # fmt: skip
    return Scored(cand, round(score, 6), 0.5, 0.5, 1.0, ())


def brute_force(scored: list[Scored], people: int, budget: int | None) -> list[tuple[str, int, int]]:
    """Reference: per merchant all q vectors over its top-10 offers; returns (merchant, score, total)."""
    top = sorted(scored, key=lambda s: (-round(s.score * 1e6), s.candidate.candidate_id))[:10]
    results = []
    for m in sorted({s.candidate.merchant_id for s in top}):
        cands = sorted(
            (s for s in top if s.candidate.merchant_id == m),
            key=lambda s: (s.candidate.item_id, s.candidate.candidate_id),
        )
        best = None
        for q in itertools.product(*[range(min(c.candidate.available, people) + 1) for c in cands]):
            if sum(q) != people:
                continue
            total = sum(c.candidate.price_vnd * k for c, k in zip(cands, q, strict=True))
            if budget is not None and total > budget:
                continue
            score = sum(round(c.score * 1e6) * k for c, k in zip(cands, q, strict=True))
            vec = tuple(
                (c.candidate.item_id, k, c.candidate.candidate_id) for c, k in zip(cands, q, strict=True) if k
            )
            key = (-score, total, m, vec)
            if best is None or key < best:
                best = key
        if best is not None:
            results.append(best)
    results.sort()
    return [(m, -s, t) for s, t, m, _ in results[:3]]


def random_offers(seed: int) -> list[Scored]:
    rng = np.random.default_rng(seed)
    out = []
    for k in range(12):
        out.append(
            offer(
                f"O{k:02d}",
                f"M{int(rng.integers(0, 4))}",
                int(rng.integers(15, 40)) * 1000,
                float(rng.choice([0.4, 0.55, 0.6, 0.7, 0.85])),
                int(rng.integers(1, 4)),
            )
        )
    return out


# ----------------------------------------------------------------------------- BR-22 and constraints
@pytest.mark.parametrize("seed", range(10))
@pytest.mark.parametrize(("people", "budget"), [(1, None), (2, 70000), (3, None), (4, 120000)])
def test_t6_matches_brute_force(seed: int, people: int, budget: int | None) -> None:
    scored = random_offers(seed)
    out = best_combos(scored, people, budget)
    got = [(c.merchant_id, round(c.score * 1e6), c.total_vnd) for c in out.combos]
    assert got == brute_force(scored, people, budget)


@pytest.mark.parametrize("seed", range(10))
def test_br22_each_combo_is_one_merchant_and_merchants_differ(seed: int) -> None:
    scored = random_offers(seed)
    by_cid = {s.candidate.candidate_id: s.candidate for s in scored}
    out = best_combos(scored, 3, 150000)
    assert len(out.combos) <= 3
    assert len({c.merchant_id for c in out.combos}) == len(out.combos)
    for combo in out.combos:
        assert {by_cid[ln.candidate_id].merchant_id for ln in combo.lines} == {combo.merchant_id}
        assert sum(ln.qty for ln in combo.lines) == 3
        assert all(ln.qty <= by_cid[ln.candidate_id].available for ln in combo.lines)
        assert combo.total_vnd == sum(ln.qty * ln.unit_price_vnd for ln in combo.lines) <= 150000


def test_t6_budget_none_means_unlimited() -> None:
    scored = [offer("A", "M1", 90000, 0.9), offer("B", "M1", 10000, 0.1)]
    assert best_combos(scored, 2, None).combos[0].lines[0].candidate_id == "A"
    limited = best_combos(scored, 2, 100000).combos[0]
    assert {ln.candidate_id: ln.qty for ln in limited.lines} == {"A": 1, "B": 1}


def test_t6_saving_and_score() -> None:
    combo = best_combos([offer("A", "M1", 30000, 0.75, available=3)], 2, None).combos[0]
    assert combo.saving_vnd == 2 * 10000
    assert combo.score == 1.5


def test_t6_only_top10_candidates_are_used() -> None:
    scored = [offer(f"O{k:02d}", f"M{k}", 20000, 0.9 - k / 100) for k in range(11)]
    out = best_combos(scored, 1, None)
    assert all(c.merchant_id != "M10" for c in out.combos)


# ----------------------------------------------------------------------------- tie-breaks
def test_t6_tie_on_score_prefers_lower_total() -> None:
    scored = [offer("A", "M1", 30000, 0.8), offer("B", "M1", 25000, 0.8)]
    combo = best_combos(scored, 1, None).combos[0]
    assert combo.lines[0].candidate_id == "B"


def test_t6_tie_on_score_and_total_prefers_smaller_merchant_id() -> None:
    scored = [offer("A", "M2", 30000, 0.8), offer("B", "M1", 30000, 0.8)]
    out = best_combos(scored, 1, None)
    assert [c.merchant_id for c in out.combos] == ["M1", "M2"]


def test_t6_tie_on_everything_prefers_smaller_item_q_vector() -> None:
    scored = [
        offer("X", "M1", 30000, 0.8, item="I02"),
        offer("Y", "M1", 30000, 0.8, item="I01"),
    ]
    combo = best_combos(scored, 2, None).combos[0]
    # (I01, 1),(I02, 1) < (I01, 2) < (I02, 2): the vector containing (I01, 1) first wins
    assert [(ln.item_id, ln.qty) for ln in combo.lines] == [("I01", 1), ("I02", 1)]


def test_t6_scores_compared_on_6_decimals() -> None:
    scored = [offer("A", "M1", 30000, 0.8000001), offer("B", "M1", 29000, 0.8)]
    assert best_combos(scored, 1, None).combos[0].lines[0].candidate_id == "B"


# ----------------------------------------------------------------------------- no match
def test_t6_no_match_when_no_merchant_has_enough_portions() -> None:
    scored = [offer("A", "M1", 30000, 0.8, available=1), offer("B", "M2", 30000, 0.8, available=1)]
    out = best_combos(scored, 2, None)
    assert out.combos == ()
    assert any("không quán nào còn đủ 2 suất" in n for n in out.meta.notes)


def test_t6_no_match_when_budget_too_small() -> None:
    out = best_combos([offer("A", "M1", 30000, 0.8)], 2, 50000)
    assert out.combos == ()
    assert any("ngân sách 50.000đ" in n and "60.000đ" in n for n in out.meta.notes)


def test_t6_rejects_non_positive_people() -> None:
    with pytest.raises(ValueError):
        best_combos([], 0, None)
