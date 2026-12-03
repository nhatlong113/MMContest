"""G1 retrieval & ranking (SYSTEM_DESIGN.md §7.4) and the ONNX E5 embedder (§16.1)."""

from __future__ import annotations

import hashlib
import subprocess
import sys
from collections.abc import Sequence
from dataclasses import replace
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from app.ai.nlu.schemas import BuyerIntent, CatalogEntry
from app.ai.nlu.text import normalize
from app.ai.retrieval import (
    MODEL_FILE,
    TOKENIZER_FILE,
    describe_exclusion,
    embed_items,
    passage_text,
    retrieve,
)
from app.ai.types import Candidate, RetrievalOut
from app.config import get_settings

MODELS_DIR = get_settings().models_dir
HAS_MODEL = (MODELS_DIR / MODEL_FILE).exists() and (MODELS_DIR / TOKENIZER_FILE).exists()


class BowEmbedder:
    """Bag of normalized words hashed into 64 dims: deterministic, fast, related texts share words."""

    model_version = "bow-fake"

    def __init__(self) -> None:
        self.passages: list[str] = []

    def _vec(self, text: str) -> np.ndarray:
        v = np.zeros(64, dtype=np.float32)
        for tok in normalize(text).split():
            v[int(hashlib.md5(tok.encode()).hexdigest(), 16) % 63] += 1.0
        v[63] = 0.1
        return v / np.linalg.norm(v)

    def embed_queries(self, texts: Sequence[str]) -> np.ndarray:
        return np.stack([self._vec(t) for t in texts])

    def embed_passages(self, texts: Sequence[str]) -> np.ndarray:
        self.passages.extend(texts)
        return np.stack([self._vec(t) for t in texts])


def cand(cid: str, **kw: Any) -> Candidate:
    base: dict[str, Any] = {
        "candidate_id": cid,
        "item_id": cid,
        "merchant_id": "M01",
        "name": "Cơm tấm sườn",
        "description": "Sườn nướng than",
        "tags": ("cơm", "sườn"),
        "category": "com",
        "is_spicy": False,
        "is_vegetarian": False,
        "allergens": (),
        "list_price_vnd": 40000,
        "price_vnd": 40000,
        "available": 5,
        "walk_distance_m": 500,
    }
    base.update(kw)
    return Candidate(**base)


def intent(**kw: Any) -> BuyerIntent:
    return BuyerIntent.model_validate(kw)


def run(
    it: BuyerIntent, cands: list[Candidate], screen: Any = "same_day", text: str = "", **kw: Any
) -> RetrievalOut:
    emb = BowEmbedder()
    return retrieve(it, text, screen, cands, emb, embed_items(emb, cands), **kw)


def reasons_of(out: RetrievalOut) -> dict[str, str]:
    return {e.candidate.candidate_id: e.reason for e in out.excluded}


# ============================================================================ hard filters
def test_br17_null_spicy_attribute_is_excluded_when_buyer_wants_not_spicy() -> None:
    out = run(intent(must={"not_spicy": True}), [cand("A", is_spicy=None), cand("B", is_spicy=False)])
    assert reasons_of(out) == {"A": "spicy_unknown"}
    assert [s.candidate.candidate_id for s in out.scored] == ["B"]


def test_br17_null_vegetarian_attribute_is_excluded() -> None:
    cands = [cand("A", is_vegetarian=None), cand("B", is_vegetarian=True), cand("C", is_vegetarian=False)]
    out = run(intent(must={"vegetarian": True}), cands)
    assert reasons_of(out) == {"A": "vegetarian_unknown", "C": "not_vegetarian"}


def test_br17_null_allergen_list_is_excluded_when_buyer_has_allergies() -> None:
    cands = [cand("A", allergens=None), cand("B", allergens=("trung",)), cand("C", allergens=())]
    out = run(intent(must={"exclude_allergens": ["dau_phong"]}), cands)
    assert reasons_of(out) == {"A": "allergens_unknown"}
    assert {s.candidate.candidate_id for s in out.scored} == {"B", "C"}


def test_br17_unknown_attributes_are_kept_without_a_constraint() -> None:
    out = run(intent(), [cand("A", is_spicy=None, is_vegetarian=None, allergens=None)])
    assert not out.excluded and len(out.scored) == 1


def test_allergen_present_and_spicy_items_are_excluded() -> None:
    cands = [cand("A", allergens=("hai_san", "trung")), cand("B", is_spicy=True), cand("C")]
    out = run(intent(must={"not_spicy": True, "exclude_allergens": ["trung"]}), cands)
    assert reasons_of(out) == {"A": "allergen:trung", "B": "spicy"}


def test_hard_filters_apply_in_spec_order() -> None:
    # over budget AND sold out AND unknown spice → budget is checked first
    a = cand("A", price_vnd=50000, list_price_vnd=50000, available=0, is_spicy=None)
    # within budget, sold out AND spicy → availability before safety
    b = cand("B", price_vnd=30000, available=0, is_spicy=True)
    # safety before avoided keywords
    c = cand("C", price_vnd=30000, is_spicy=True, name="Cơm hành")
    out = run(intent(budget_per_meal_vnd=40000, must={"not_spicy": True}, avoid_keywords=["hành"]), [a, b, c])
    assert reasons_of(out) == {"A": "over_budget", "B": "insufficient_qty", "C": "spicy"}


def test_budget_is_per_meal_and_not_applied_to_golden_hour_combos() -> None:
    cands = [cand("A", price_vnd=45000, list_price_vnd=50000), cand("B", price_vnd=40000)]
    it = intent(budget_per_meal_vnd=40000, budget_total_vnd=40000)
    assert reasons_of(run(it, cands, "meal_plan")) == {"A": "over_budget"}
    assert reasons_of(run(it, cands, "golden_hour")) == {}


def test_availability_needs_qty_but_golden_hour_only_one() -> None:
    cands = [cand("A", available=1), cand("B", available=3)]
    assert reasons_of(run(intent(), cands, "same_day", qty_needed=2)) == {"A": "insufficient_qty"}
    assert reasons_of(run(intent(people=3), cands, "golden_hour", qty_needed=3)) == {}
    assert reasons_of(run(intent(), [cand("Z", available=0)], "golden_hour")) == {"Z": "insufficient_qty"}


def test_avoid_keywords_match_name_or_tags_not_description() -> None:
    cands = [
        cand("A", name="Bún bò Huế", tags=("bún",)),
        cand("B", name="Cơm gà", tags=("gà", "hanh phi")),
        cand("C", name="Cơm sườn", tags=("cơm",), description="có hành phi"),
        cand("D", name="Bò bía", tags=("cuốn",)),
    ]
    out = run(intent(avoid_keywords=["hành", "bún bò"]), cands)
    assert reasons_of(out) == {"A": "avoid_keyword:bún bò", "B": "avoid_keyword:hành"}


def test_describe_exclusion_templates() -> None:
    it = intent(budget_per_meal_vnd=40000, must={"exclude_allergens": ["dau_phong"]})
    out = run(it, [cand("A", price_vnd=45000, list_price_vnd=45000), cand("B", allergens=None)], "meal_plan")
    texts = {e.candidate.candidate_id: describe_exclusion(e, it) for e in out.excluded}
    assert texts == {
        "A": "Vượt ngân sách: 45.000đ > 40.000đ/suất",
        "B": "Quán chưa khai báo thành phần dị ứng",
    }


# ============================================================================ scoring
def test_scoring_without_food_terms_uses_neutral_relevance() -> None:
    a = cand("A", list_price_vnd=50000, price_vnd=40000)  # 20 % off → V = 0.5
    out = run(intent(budget_per_meal_vnd=45000), [a], "same_day", text="45k một bữa")
    s = out.scored[0]
    assert (s.r, s.v, s.u) == (0.5, 0.5, 1.0)
    assert s.score == round(0.5 * 0.5 + 0.3 * 0.5 + 0.2 * 1.0, 6) == 0.6
    assert "no_food_terms" in out.meta.notes


@pytest.mark.parametrize(
    ("list_price", "price", "v"),
    [
        (40000, 40000, 0.0),
        (50000, 40000, 0.5),
        (50000, 30000, 1.0),
        (50000, 20000, 1.0),
        (30000, 28000, 0.166667),
    ],
)
def test_value_score_formula(list_price: int, price: int, v: float) -> None:
    out = run(intent(), [cand("A", list_price_vnd=list_price, price_vnd=price)])
    assert out.scored[0].v == v


def test_soft_score_counts_keywords_as_one_criterion() -> None:
    it = intent(prefer={"keywords": ["cơm", "bún"], "near": True})
    cands = [
        cand("A", name="Cơm gà", walk_distance_m=300),  # keyword ✓, near ✓ (≤ 300 m)
        cand("B", name="Cơm sườn", walk_distance_m=301),  # keyword ✓, near ✗
        cand("C", name="Bánh mì", tags=("bánh mì",), description="", walk_distance_m=900),  # none
    ]
    u = {s.candidate.candidate_id: s.u for s in run(it, cands, text="cơm hoặc bún gần").scored}
    assert u == {"A": 1.0, "B": 0.5, "C": 0.0}


def test_soft_score_categories() -> None:
    it = intent(prefer={"categories": ["do_uong"]})
    u = {
        s.candidate.candidate_id: s.u
        for s in run(it, [cand("A", category="do_uong"), cand("B")], text="đồ uống").scored
    }
    assert u == {"A": 1.0, "B": 0.0}


def test_relevance_is_cosine_rescaled_and_ranks_semantic_match_first() -> None:
    emb = BowEmbedder()
    bun = cand("B1", name="Bún bò Huế", description="bún bò cay", tags=("bún", "bò"), category="bun_pho")
    com = cand("C1", name="Cơm tấm sườn", description="sườn nướng", tags=("cơm", "sườn"))
    items = embed_items(emb, [bun, com])
    it = intent(prefer={"keywords": ["bún bò"]})
    out = retrieve(it, "muốn ăn bún bò", "same_day", [com, bun], emb, items)
    assert [s.candidate.candidate_id for s in out.scored] == ["B1", "C1"]
    e_q = emb.embed_queries(["bún bò muốn ăn bún bò"])[0]
    for s in out.scored:
        cos = float(np.dot(e_q, items[s.candidate.item_id]))
        assert s.r == round((cos + 1) / 2, 6)
        assert s.score == round(0.5 * ((cos + 1) / 2) + 0.3 * s.v + 0.2 * s.u, 6)
    assert out.meta.module == "G1" and out.meta.model_version == "g1-v1+bow-fake"


def test_ordering_best_first_with_candidate_id_tie_break() -> None:
    cands = [cand("C"), cand("A"), cand("B", list_price_vnd=50000, price_vnd=40000), cand("D")]
    out = run(intent(), cands)
    assert [s.candidate.candidate_id for s in out.scored] == ["B", "A", "C", "D"]
    assert all(0.0 <= s.score <= 1.0 for s in out.scored)


def test_br21_reasons_are_templates_from_structured_facts() -> None:
    it = intent(
        budget_per_meal_vnd=40000, must={"not_spicy": True}, prefer={"keywords": ["cơm"], "near": True}
    )
    c = cand("A", list_price_vnd=40000, price_vnd=32000, walk_distance_m=250)
    reasons = run(it, [c], "meal_plan", text="cơm không cay 40k gần").scored[0].reasons
    assert reasons == (
        "Vừa ngân sách: 32.000đ ≤ 40.000đ/suất",
        "Không cay (quán đã xác nhận)",
        "Tiết kiệm 8.000đ so với giá thường",
        "Khớp 'cơm' bạn muốn",
        "Gần: 250 m đi bộ",
    )


def test_missing_item_embedding_is_computed_on_the_fly() -> None:
    emb = BowEmbedder()
    c = cand("A", name="Phở bò", tags=("phở",))
    out = retrieve(intent(prefer={"keywords": ["phở"]}), "phở", "same_day", [c], emb, {})
    assert out.scored and "item_embeddings_computed:1" in out.meta.notes
    assert emb.passages == [passage_text("Phở bò", "Sườn nướng than", ("phở",))]


def test_without_embedder_relevance_is_neutral_and_noted() -> None:
    out = retrieve(intent(prefer={"keywords": ["phở"]}), "phở", "same_day", [cand("A")], None, {})
    assert out.scored[0].r == 0.5 and "e5_unavailable" in out.meta.notes


def test_everything_excluded_reports_no_match() -> None:
    out = run(intent(must={"vegetarian": True}), [cand("A"), cand("B", is_vegetarian=None)])
    assert not out.scored and len(out.excluded) == 2 and "no_match" in out.meta.notes


def test_golden_hour_offers_with_same_item_share_the_item_embedding() -> None:
    emb = BowEmbedder()
    base = cand("I0101", name="Cơm gà", tags=("cơm", "gà"))
    offers = [replace(base, candidate_id="OFF-2"), replace(base, candidate_id="OFF-1")]
    items = embed_items(emb, offers)
    out = retrieve(intent(prefer={"keywords": ["gà"]}), "gà", "golden_hour", offers, emb, items)
    assert list(items) == ["I0101"]
    assert [s.candidate.candidate_id for s in out.scored] == ["OFF-1", "OFF-2"]


# ============================================================================ real ONNX model
@pytest.fixture(scope="module")
def real_embedder() -> Any:
    if not HAS_MODEL:
        pytest.skip("models/e5-small-int8.onnx not built (run scripts/build_e5.py)")
    from app.ai.retrieval import Embedder

    return Embedder()


@pytest.mark.slow
def test_real_e5_embeddings_are_normalized_and_semantic(real_embedder: Any) -> None:
    q = real_embedder.embed_queries(["cơm sườn nướng"])
    p = real_embedder.embed_passages(["Cơm tấm sườn nướng, bì chả", "Trà sữa trân châu", "Bún bò Huế cay"])
    assert q.shape == (1, 384) and p.shape == (3, 384) and q.dtype == np.float32
    assert np.allclose(np.linalg.norm(p, axis=1), 1.0, atol=1e-5)
    sims = p @ q[0]
    assert int(np.argmax(sims)) == 0
    # batching and caching give the same vectors
    again = real_embedder.embed_passages(["Trà sữa trân châu"])
    assert np.allclose(again[0], p[1], atol=1e-6)


@pytest.mark.slow
def test_real_e5_retrieval_and_h2_matching(real_embedder: Any) -> None:
    from app.ai.nlu.matching import match_name

    cands = [
        cand(
            "I1",
            name="Bún bò Huế",
            description="Bún bò cay nồng, chả cua",
            tags=("bún", "bò"),
            category="bun_pho",
        ),
        cand("I2", name="Cơm tấm sườn nướng", description="Sườn heo nướng than", tags=("cơm", "sườn")),
        cand("I3", name="Trà đào cam sả", description="Đồ uống mát", tags=("trà",), category="do_uong"),
    ]
    items = embed_items(real_embedder, cands)
    out = retrieve(
        intent(prefer={"keywords": ["bún bò"]}), "thèm bún bò", "same_day", cands, real_embedder, items
    )
    assert out.scored[0].candidate.candidate_id == "I1"

    catalog = [
        CatalogEntry("G01", "Sườn heo", ("sườn",), "g"),
        CatalogEntry("G02", "Gạo tẻ", ("gạo",), "g"),
        CatalogEntry("G03", "Trứng gà", ("trứng",), "cai"),
    ]
    assert match_name("hột gà", catalog, real_embedder).matched_id == "G03"
    assert match_name("xe máy", catalog, real_embedder).matched_id is None


@pytest.mark.slow
def test_real_e5_memory_budget() -> None:
    """§16.1: loading E5 + encoding 50 texts must leave most of the 512 MB for the rest of the app."""
    if not HAS_MODEL or not Path("/proc/self/status").exists():
        pytest.skip("model not built or no /proc (Linux only)")
    # VmHWM is the peak RSS of this process image (ru_maxrss would inherit the parent's peak across exec).
    code = (
        "from app.ai.retrieval import Embedder\n"
        "e = Embedder()\n"
        "e.embed_passages([f'Cơm tấm sườn nướng số {i}, bì chả, đồ chua' for i in range(50)])\n"
        "print(next(l.split()[1] for l in open('/proc/self/status') if l.startswith('VmHWM')))\n"
    )
    backend = Path(__file__).resolve().parents[2]
    res = subprocess.run(
        [sys.executable, "-c", code], cwd=backend, capture_output=True, text=True, check=True
    )
    peak_mb = int(res.stdout.strip().splitlines()[-1]) / 1024
    assert peak_mb < 320, f"peak RSS {peak_mb:.0f} MB"
