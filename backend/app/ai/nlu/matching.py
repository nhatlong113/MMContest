"""H2 name matching and unit conversion (SYSTEM_DESIGN.md §7.3) — deterministic, shared by LLM and rules.

* Name: normalize (no diacritics, lower case) → exact alias/name match → else raw E5 cosine against the
  merchant's catalogue (each entry scored by its best name/alias); accept when top-1 ≥ 0.88 and
  top-1 − top-2 ≥ 0.02, otherwise ``matched_id = None`` and ask.
* Unit: ký/kg ×1000 g, lạng ×100 g, lít ×1000 ml (only for the matching base unit); count words only
  become integers when ``base_unit = cai``; anything else → ``quantity_base = None`` + a question.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

import numpy as np

from app.ai.nlu.schemas import (
    QUANTITY_BASE_MAX,
    CatalogEntry,
    ExtractedItem,
    ItemIssue,
    MerchantContext,
    UtteranceItem,
)
from app.ai.nlu.text import normalize
from app.ai.retrieval import TextEmbedder

MATCH_THRESHOLD = 0.88
MATCH_MARGIN = 0.02
N_SUGGESTIONS = 3

_KG = {"kg", "kgs", "kilo", "ki lo", "ky", "ki", "can", "kilogram"}
_LANG = {"lang"}
_G = {"g", "gr", "gram", "gam"}
_L = {"l", "lit", "liter", "litre"}
_ML = {"ml", "mililit"}
_COUNT = {
    "qua", "trai", "cai", "hop", "suat", "phan", "con", "cu", "mieng", "chiec", "bo", "goi", "chai", "lon",
    "bich", "tui", "to", "dia", "chen", "ly", "coc", "o", "cuon", "cay", "tep", "nhanh",
}  # fmt: skip
_COUNT_MULT = {"chuc": 10, "ta": 12}
_MULTI_CONTAINERS = {"vi", "khay", "thung", "ket", "bao", "xau"}
_BASE_LABEL = {"g": "gam", "ml": "ml", "cai": "cái"}


@dataclass(frozen=True)
class NameMatch:
    matched_id: str | None
    score: float | None
    suggestions: tuple[str, ...]
    issue: ItemIssue | None


def match_name(
    raw_name: str,
    catalog: Sequence[CatalogEntry],
    embedder: TextEmbedder | None,
    *,
    threshold: float = MATCH_THRESHOLD,
    margin: float = MATCH_MARGIN,
) -> NameMatch:
    key = normalize(raw_name)
    exact = sorted(
        {
            e.entry_id
            for e in catalog
            if key and key in {normalize(e.name), *(normalize(a) for a in e.aliases)}
        }
    )
    if len(exact) == 1:
        return NameMatch(exact[0], 1.0, (), None)
    if len(exact) > 1:
        return NameMatch(None, 1.0, tuple(exact[:N_SUGGESTIONS]), "name_ambiguous")
    if embedder is None or not catalog or not key:
        return NameMatch(None, None, (), "name_unmatched")

    texts: list[str] = []
    owner: list[int] = []
    for k, e in enumerate(catalog):
        for s in dict.fromkeys([e.name, *e.aliases]):
            texts.append(s)
            owner.append(k)
    q = embedder.embed_queries([raw_name])[0]
    cand = embedder.embed_queries(texts)  # symmetric short-text similarity: "query: " on both sides
    cos = cand @ q
    best = np.full(len(catalog), -1.0)
    for idx, k in enumerate(owner):
        best[k] = max(best[k], float(cos[idx]))
    order = sorted(range(len(catalog)), key=lambda k: (-round(float(best[k]), 6), catalog[k].entry_id))
    top1 = float(best[order[0]])
    top2 = float(best[order[1]]) if len(order) > 1 else -1.0
    suggestions = tuple(catalog[k].entry_id for k in order[:N_SUGGESTIONS])
    score = round(top1, 6)
    if top1 >= threshold and top1 - top2 >= margin:
        return NameMatch(catalog[order[0]].entry_id, score, (), None)
    issue: ItemIssue = "name_ambiguous" if top1 >= threshold else "name_unmatched"
    return NameMatch(None, score, suggestions, issue)


def _unit_key(unit_raw: str | None) -> str | None:
    if unit_raw is None:
        return None
    key = normalize(unit_raw)
    return key or None


def _to_int(value: Decimal) -> int:
    return int(value.to_integral_value(rounding=ROUND_HALF_UP))


def convert_quantity(
    quantity: float | None, unit_raw: str | None, base_unit: str, context: MerchantContext
) -> tuple[int | None, ItemIssue | None]:
    """Quantity as said → integer in the entry's base unit, or ``(None, issue)``."""
    if quantity is None:
        return None, "quantity_missing"
    q = Decimal(repr(float(quantity)))
    if q < 0:
        return None, "quantity_negative"
    unit = _unit_key(unit_raw)
    base = "cai" if context != "ingredient_stock" else base_unit

    if unit in _MULTI_CONTAINERS:
        return None, "unit_needs_size"
    if unit is None or unit in _COUNT or unit in _COUNT_MULT:
        if base != "cai":
            return None, ("unit_missing" if unit is None else "unit_needs_size")
        value = q * _COUNT_MULT.get(unit or "", 1)
        if value != value.to_integral_value():
            return None, "quantity_not_integer"
        return _checked(int(value))
    factor: dict[str, tuple[str, int]] = {
        **dict.fromkeys(_KG, ("g", 1000)),
        **dict.fromkeys(_LANG, ("g", 100)),
        **dict.fromkeys(_G, ("g", 1)),
        **dict.fromkeys(_L, ("ml", 1000)),
        **dict.fromkeys(_ML, ("ml", 1)),
    }
    if unit not in factor:
        return None, "unit_unknown"
    needed_base, mult = factor[unit]
    if base != needed_base:
        return None, "unit_mismatch"
    return _checked(_to_int(q * mult))


def _checked(value: int) -> tuple[int | None, ItemIssue | None]:
    if value > QUANTITY_BASE_MAX:
        return None, "quantity_too_large"
    return value, None


def question_for(issue: ItemIssue, name: str, unit_raw: str | None, base_unit: str | None) -> str:
    """Template question (BR-21) shown next to the draft line."""
    base = _BASE_LABEL.get(base_unit or "", base_unit or "")
    unit = unit_raw or ""
    questions: dict[str, str] = {
        "name_unmatched": f"Không tìm thấy “{name}” trong danh mục của quán. Bạn chọn giúp mục tương ứng?",
        "name_ambiguous": f"“{name}” khớp với nhiều mục. Bạn chọn giúp mục đúng?",
        "quantity_missing": f"Còn bao nhiêu {name}?",
        "quantity_negative": f"Số lượng không được âm. Bạn kiểm tra lại số {name}?",
        "quantity_not_integer": f"{name} tính theo {base}, số lượng phải là số nguyên. Bạn nhập lại?",
        "quantity_too_large": f"Số lượng {name} quá lớn. Bạn kiểm tra lại?",
        "unit_missing": f"{name} tính theo {base}: bạn nói rõ đơn vị (ví dụ “2 ký”, “500 ml”)?",
        "unit_mismatch": f"Đơn vị “{unit}” không dùng được cho {name} (tính theo {base}). Bạn nhập lại?",
        "unit_needs_size": f"Mỗi {unit} {name} bao nhiêu {base}?",
        "unit_unknown": f"Chưa hiểu đơn vị “{unit}”. Bạn nhập lại {name} theo {base}?",
    }
    return questions[issue]


def resolve_item(
    item: ExtractedItem,
    catalog: Sequence[CatalogEntry],
    context: MerchantContext,
    embedder: TextEmbedder | None,
) -> UtteranceItem:
    m = match_name(item.raw_name, catalog, embedder)
    if m.matched_id is None:
        assert m.issue is not None
        return UtteranceItem(
            raw_name=item.raw_name,
            matched_id=None,
            match_score=m.score,
            quantity=item.quantity,
            unit_raw=item.unit_raw,
            quantity_base=None,
            issue=m.issue,
            question=question_for(m.issue, item.raw_name, item.unit_raw, None),
            suggestions=list(m.suggestions),
        )
    entry = next(e for e in catalog if e.entry_id == m.matched_id)
    base_unit = entry.base_unit if context == "ingredient_stock" else "cai"
    qty_base, issue = convert_quantity(item.quantity, item.unit_raw, base_unit, context)
    return UtteranceItem(
        raw_name=item.raw_name,
        matched_id=m.matched_id,
        match_score=m.score,
        quantity=item.quantity,
        unit_raw=item.unit_raw,
        quantity_base=qty_base,
        issue=issue,
        question=question_for(issue, entry.name, item.unit_raw, base_unit) if issue else None,
    )
