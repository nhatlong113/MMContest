"""Precomputed menu-item embeddings for G1 (§7.4, §16.1).

The E5 embedder itself is loaded once per process by the API layer (``app.api.v1.embedding``) and
passed in; the item passages are embedded once per embedder instance. Without an embedder G1 still
works without the semantic score (``R = 0.5``) and callers mark ``fallback_used``.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Mapping
from dataclasses import dataclass, field

from app.ai.retrieval import TextEmbedder, Vector, embed_items
from app.ai.types import Candidate
from app.services.refdata import RefData

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class SemanticIndex:
    embedder: TextEmbedder | None
    item_embeddings: Mapping[str, Vector] = field(default_factory=dict)
    error: str | None = None

    @property
    def available(self) -> bool:
        return self.embedder is not None


DISABLED = SemanticIndex(None, {}, "disabled")

_LOCK = threading.Lock()
_CACHE: dict[int, SemanticIndex] = {}


def _passage_candidates(ref: RefData) -> list[Candidate]:
    return [
        Candidate(
            candidate_id=it.item_id,
            item_id=it.item_id,
            merchant_id=it.merchant_id,
            name=it.name,
            description=it.description,
            tags=it.tags,
            category=it.category,
            is_spicy=it.is_spicy,
            is_vegetarian=it.is_vegetarian,
            allergens=it.allergens,
            list_price_vnd=it.default_list_price_vnd,
            price_vnd=it.default_list_price_vnd,
            available=0,
            walk_distance_m=0,
        )
        for it in ref.items.values()
    ]


def build_index(embedder: TextEmbedder, ref: RefData) -> SemanticIndex:
    return SemanticIndex(embedder, embed_items(embedder, _passage_candidates(ref)), None)


def index_for(embedder: TextEmbedder | None, ref: RefData) -> SemanticIndex:
    """Item embeddings for ``embedder``, computed once per embedder instance (thread-safe).
    ``None`` (model not loadable) → :data:`DISABLED`; an embedding failure is also a fallback."""
    if embedder is None:
        return DISABLED
    key = id(embedder)
    hit = _CACHE.get(key)
    if hit is not None and hit.embedder is embedder:
        return hit
    with _LOCK:
        hit = _CACHE.get(key)
        if hit is not None and hit.embedder is embedder:
            return hit
        try:
            idx = build_index(embedder, ref)
        except Exception as exc:  # pragma: no cover - corrupt model at run time
            log.warning("E5 item embeddings unavailable: %s", exc)
            idx = SemanticIndex(None, {}, f"{type(exc).__name__}: {exc}")
        _CACHE[key] = idx
        return idx
