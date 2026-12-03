"""G1 — retrieval & ranking (SYSTEM_DESIGN.md §7.4) and the E5 embedder used by G1/H2 (§16.1).

* :class:`Embedder` runs ``intfloat/multilingual-e5-small`` quantized to int8 with ONNX Runtime (CPU only,
  no PyTorch): mean pooling over the attention mask, L2-normalized, ``"query: "`` / ``"passage: "`` prefixes.
* :func:`retrieve` applies the hard filters in order (with an exclusion code per candidate) and scores
  the rest with ``S = 0.5·R + 0.3·V + 0.2·U`` (rounded to 6 decimals), best first, ties by candidate_id.
"""

from __future__ import annotations

import json
import threading
import time
from collections import OrderedDict
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path
from typing import Any, Protocol

import numpy as np
from numpy.typing import NDArray

from app.ai.nlu.schemas import ALLERGEN_LABELS, BuyerIntent, Screen
from app.ai.nlu.text import contains_phrase, format_vnd, normalize
from app.ai.types import Candidate, Excluded, RetrievalOut, RunMeta, Scored

MODEL_FILE = "e5-small-int8.onnx"
TOKENIZER_FILE = "e5-tokenizer.json"
MANIFEST_FILE = "e5-manifest.json"
G1_VERSION = "g1-v1"

W_R, W_V, W_U = 0.5, 0.3, 0.2
FULL_DISCOUNT = 0.4  # 40 % off or more → V = 1
NEAR_M = 300
NO_FOOD_R = 0.5

CATEGORY_LABELS: dict[str, str] = {
    "com": "cơm",
    "bun_pho": "bún/phở",
    "banh_mi": "bánh mì",
    "xoi": "xôi",
    "do_uong": "đồ uống",
}

Vector = NDArray[np.float32]


class TextEmbedder(Protocol):
    """What G1 and H2 need from an embedder (the ONNX :class:`Embedder` or a test fake)."""

    @property
    def model_version(self) -> str: ...

    def embed_queries(self, texts: Sequence[str]) -> Vector: ...

    def embed_passages(self, texts: Sequence[str]) -> Vector: ...


# ============================================================================ embedder
class Embedder:
    """E5-small int8 on ONNX Runtime (CPUExecutionProvider). Load once at start-up and share."""

    def __init__(
        self,
        model_path: Path | None = None,
        tokenizer_path: Path | None = None,
        *,
        max_length: int = 256,
        threads: int = 1,
        batch_size: int = 32,
        cache_size: int = 4096,
    ) -> None:
        import onnxruntime as ort
        from tokenizers import Tokenizer

        if model_path is None or tokenizer_path is None:
            from app.config import get_settings

            models_dir = get_settings().models_dir
            model_path = model_path or models_dir / MODEL_FILE
            tokenizer_path = tokenizer_path or models_dir / TOKENIZER_FILE

        opts = ort.SessionOptions()
        opts.intra_op_num_threads = threads
        opts.inter_op_num_threads = 1
        opts.enable_cpu_mem_arena = False  # keeps RSS low on the 512 MB tier (§16.1)
        self._session: Any = ort.InferenceSession(
            str(model_path), sess_options=opts, providers=["CPUExecutionProvider"]
        )
        self._input_names = {i.name for i in self._session.get_inputs()}

        tok = Tokenizer.from_file(str(tokenizer_path))
        tok.enable_truncation(max_length=max_length)
        pad_id = tok.token_to_id("<pad>")
        tok.enable_padding(pad_id=pad_id if pad_id is not None else 1, pad_token="<pad>")
        self._tokenizer = tok
        self._batch_size = batch_size
        self._cache: OrderedDict[str, Vector] = OrderedDict()
        self._cache_size = cache_size
        self._lock = threading.Lock()  # FastAPI runs sync handlers in a thread pool
        self._model_version = _model_version(Path(model_path))

    @property
    def model_version(self) -> str:
        return self._model_version

    @property
    def dim(self) -> int:
        out = self._session.get_outputs()[0].shape[-1]
        return int(out) if isinstance(out, int) else 384

    def encode(self, texts: Sequence[str]) -> Vector:
        """Embed already-prefixed texts → (n, d) float32, rows L2-normalized (LRU-cached per text)."""
        if not texts:
            return np.zeros((0, self.dim), np.float32)
        with self._lock:
            todo = list(dict.fromkeys(t for t in texts if t not in self._cache))
            fresh: dict[str, Vector] = {}
            for start in range(0, len(todo), self._batch_size):
                batch = todo[start : start + self._batch_size]
                fresh.update(zip(batch, self._run(batch), strict=True))
            rows = [fresh[t] if t in fresh else self._cache[t] for t in texts]
            for t, vec in zip(texts, rows, strict=True):
                self._cache[t] = vec
                self._cache.move_to_end(t)
            out = np.stack(rows)
            while len(self._cache) > self._cache_size:
                self._cache.popitem(last=False)
        return out.astype(np.float32, copy=False)

    def embed_queries(self, texts: Sequence[str]) -> Vector:
        return self.encode([f"query: {t}" for t in texts])

    def embed_passages(self, texts: Sequence[str]) -> Vector:
        return self.encode([f"passage: {t}" for t in texts])

    def _run(self, batch: list[str]) -> Vector:
        enc = self._tokenizer.encode_batch(batch)
        ids = np.array([e.ids for e in enc], dtype=np.int64)
        mask = np.array([e.attention_mask for e in enc], dtype=np.int64)
        feeds: dict[str, NDArray[np.int64]] = {"input_ids": ids, "attention_mask": mask}
        if "token_type_ids" in self._input_names:
            feeds["token_type_ids"] = np.zeros_like(ids)
        hidden = np.asarray(self._session.run(None, feeds)[0], dtype=np.float32)
        m = mask[:, :, None].astype(np.float32)
        pooled = (hidden * m).sum(axis=1) / np.clip(m.sum(axis=1), 1e-9, None)
        norms = np.linalg.norm(pooled, axis=1, keepdims=True)
        result: Vector = (pooled / np.clip(norms, 1e-12, None)).astype(np.float32)
        return result


def _model_version(model_path: Path) -> str:
    manifest = model_path.with_name(MANIFEST_FILE)
    try:
        data = json.loads(manifest.read_text())
        return f"e5-small-int8@{str(data['revision'])[:8]}"
    except (OSError, ValueError, KeyError):
        return "e5-small-int8"


# ============================================================================ item passages
def passage_text(name: str, description: str, tags: Iterable[str]) -> str:
    """Text embedded for a menu item: name + description + tags (§7.4, without the prefix)."""
    tag_text = ", ".join(t for t in tags if t)
    return ". ".join(p for p in (name.strip(), description.strip(), tag_text) if p)


def embed_items(embedder: TextEmbedder, items: Sequence[Candidate]) -> dict[str, Vector]:
    """Precompute ``item_id → e_i`` (build time, saved as .npy by the caller)."""
    unique = {c.item_id: c for c in items}
    ids = sorted(unique)
    vecs = embedder.embed_passages(
        [passage_text(unique[i].name, unique[i].description, unique[i].tags) for i in ids]
    )
    return {i: vecs[k] for k, i in enumerate(ids)}


# ============================================================================ G1
def describe_exclusion(ex: Excluded, intent: BuyerIntent) -> str:
    """Vietnamese text for an exclusion code (BR-17: always say why; BR-21: template, not LLM)."""
    code, _, arg = ex.reason.partition(":")
    c = ex.candidate
    if code == "over_budget":
        budget = intent.budget_per_meal_vnd or 0
        return f"Vượt ngân sách: {format_vnd(c.price_vnd)} > {format_vnd(budget)}/suất"
    if code == "insufficient_qty":
        return f"Không đủ suất: còn {c.available}"
    if code == "spicy":
        return "Món cay"
    if code == "spicy_unknown":
        return "Quán chưa xác nhận món có cay hay không"
    if code == "not_vegetarian":
        return "Không phải món chay"
    if code == "vegetarian_unknown":
        return "Quán chưa xác nhận món có chay hay không"
    if code == "allergen":
        return f"Có {ALLERGEN_LABELS.get(arg, arg)}"
    if code == "allergens_unknown":
        return "Quán chưa khai báo thành phần dị ứng"
    if code == "avoid_keyword":
        return f"Có '{arg}' bạn muốn tránh"
    return ex.reason


def _exclusion(c: Candidate, intent: BuyerIntent, screen: Screen, need: int) -> str | None:
    budget = intent.budget_per_meal_vnd
    # 1. price ≤ per-meal budget (meal plan / same day); combos are checked in T6
    if screen != "golden_hour" and budget is not None and c.price_vnd > budget:
        return "over_budget"
    # 2. availability
    if c.available < need:
        return "insufficient_qty"
    # 3. safety / allergens — BR-17: unknown (None) attributes are excluded
    must = intent.must
    if must.not_spicy:
        if c.is_spicy is None:
            return "spicy_unknown"
        if c.is_spicy:
            return "spicy"
    if must.vegetarian:
        if c.is_vegetarian is None:
            return "vegetarian_unknown"
        if not c.is_vegetarian:
            return "not_vegetarian"
    if must.exclude_allergens:
        if c.allergens is None:
            return "allergens_unknown"
        hit = next((a for a in must.exclude_allergens if a in c.allergens), None)
        if hit is not None:
            return f"allergen:{hit}"
    # 4. avoided keywords in name/tags
    hay = " | ".join([normalize(c.name), *(normalize(t) for t in c.tags)])
    for kw in intent.avoid_keywords:
        if contains_phrase(hay, normalize(kw)):
            return f"avoid_keyword:{kw}"
    return None


def _soft(c: Candidate, intent: BuyerIntent) -> tuple[float, list[str]]:
    """U = satisfied soft criteria / present soft criteria (keywords count as one), 1 if none."""
    present = 0
    satisfied = 0
    reasons: list[str] = []
    prefer = intent.prefer
    if prefer.keywords:
        present += 1
        hay = " | ".join([normalize(c.name), normalize(c.description), *(normalize(t) for t in c.tags)])
        matched = [k for k in prefer.keywords if contains_phrase(hay, normalize(k))]
        if matched:
            satisfied += 1
            reasons.append("Khớp " + ", ".join(f"'{k}'" for k in matched) + " bạn muốn")
    if prefer.categories:
        present += 1
        if c.category in prefer.categories:
            satisfied += 1
            reasons.append(f"Đúng loại món bạn chọn ({CATEGORY_LABELS.get(c.category, c.category)})")
    if prefer.near:
        present += 1
        if c.walk_distance_m <= NEAR_M:
            satisfied += 1
            reasons.append(f"Gần: {c.walk_distance_m} m đi bộ")
    return (satisfied / present if present else 1.0), reasons


def _value(c: Candidate) -> float:
    p = c.list_price_vnd
    if p <= 0:
        return 0.0
    return min(1.0, max(0.0, ((p - c.price_vnd) / p) / FULL_DISCOUNT))


def _hard_reasons(c: Candidate, intent: BuyerIntent, screen: Screen) -> list[str]:
    reasons: list[str] = []
    budget = intent.budget_per_meal_vnd
    if screen != "golden_hour" and budget is not None:
        reasons.append(f"Vừa ngân sách: {format_vnd(c.price_vnd)} ≤ {format_vnd(budget)}/suất")
    if intent.must.not_spicy:
        reasons.append("Không cay (quán đã xác nhận)")
    if intent.must.vegetarian:
        reasons.append("Món chay (quán đã xác nhận)")
    if intent.must.exclude_allergens:
        labels = ", ".join(ALLERGEN_LABELS[a] for a in intent.must.exclude_allergens)
        reasons.append(f"Không có {labels} (quán đã khai báo)")
    return reasons


def query_text(intent: BuyerIntent, text: str) -> str:
    """e_q input: preferred keywords + original text (§7.4)."""
    return " ".join([*intent.prefer.keywords, text]).strip()


def retrieve(
    intent: BuyerIntent,
    text: str,
    screen: Screen,
    candidates: Sequence[Candidate],
    embedder: TextEmbedder | None,
    item_embeddings: Mapping[str, Vector],
    *,
    qty_needed: int = 1,
) -> RetrievalOut:
    """G1: hard filters (in order, with exclusion codes) → R/V/U scores → best first.

    ``qty_needed`` is the number of portions per candidate (meal plan / same day: 1). Golden-hour
    combos only need ``available ≥ 1`` (T6 combines quantities).
    """
    t0 = time.perf_counter()
    need = 1 if screen == "golden_hour" else max(1, qty_needed)
    notes: list[str] = []
    excluded: list[Excluded] = []
    kept: list[Candidate] = []
    for c in sorted(candidates, key=lambda x: x.candidate_id):
        reason = _exclusion(c, intent, screen, need)
        if reason is None:
            kept.append(c)
        else:
            excluded.append(Excluded(candidate=c, reason=reason))

    has_food = bool(intent.prefer.keywords or intent.prefer.categories)
    relevance: dict[str, float] = {}
    model_version = G1_VERSION
    if kept and has_food and embedder is not None:
        model_version = f"{G1_VERSION}+{embedder.model_version}"
        e_q = embedder.embed_queries([query_text(intent, text)])[0]
        missing = sorted({c.item_id for c in kept if c.item_id not in item_embeddings})
        computed: dict[str, Vector] = {}
        if missing:
            by_id = {c.item_id: c for c in kept}
            vecs = embedder.embed_passages(
                [passage_text(by_id[i].name, by_id[i].description, by_id[i].tags) for i in missing]
            )
            computed = {i: vecs[k] for k, i in enumerate(missing)}
            notes.append(f"item_embeddings_computed:{len(missing)}")
        for c in kept:
            e_i = item_embeddings.get(c.item_id)
            if e_i is None:
                e_i = computed[c.item_id]
            cos = float(np.clip(np.dot(e_q, e_i), -1.0, 1.0))
            relevance[c.candidate_id] = (cos + 1.0) / 2.0
    elif has_food and embedder is None:
        notes.append("e5_unavailable")
    if not has_food:
        notes.append("no_food_terms")

    scored: list[Scored] = []
    for c in kept:
        r = relevance.get(c.candidate_id, NO_FOOD_R)
        v = _value(c)
        u, soft_reasons = _soft(c, intent)
        s = round(W_R * r + W_V * v + W_U * u, 6)
        reasons = _hard_reasons(c, intent, screen)
        if c.price_vnd < c.list_price_vnd:
            reasons.append(f"Tiết kiệm {format_vnd(c.list_price_vnd - c.price_vnd)} so với giá thường")
        reasons.extend(soft_reasons)
        scored.append(
            Scored(candidate=c, score=s, r=round(r, 6), v=round(v, 6), u=round(u, 6), reasons=tuple(reasons))
        )
    scored.sort(key=lambda x: (-x.score, x.candidate.candidate_id))
    if not scored and candidates:
        notes.append("no_match")
    meta = RunMeta(
        module="G1",
        model_version=model_version,
        status="ok",
        latency_ms=int((time.perf_counter() - t0) * 1000),
        notes=tuple(notes),
    )
    return RetrievalOut(scored=tuple(scored), excluded=tuple(excluded), meta=meta)
