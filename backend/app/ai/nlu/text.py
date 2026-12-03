"""Vietnamese text helpers shared by H1/H2/G1 (pure, no I/O).

``fold`` strips diacritics character by character, so ``len(fold(s)) == len(s)`` for NFC text: regexes
can run on the folded (ASCII) text and the spans can be read back from the original text.
"""

from __future__ import annotations

import re
import unicodedata


def _build_fold_table() -> dict[int, str]:
    table: dict[int, str] = {}
    for start, end in ((0x00C0, 0x0250), (0x1E00, 0x1F00)):
        for cp in range(start, end):
            ch = chr(cp)
            base = unicodedata.normalize("NFD", ch)[0]
            if base != ch and base.isascii():
                table[cp] = base
    table[ord("đ")] = "d"
    table[ord("Đ")] = "D"
    return table


_FOLD = _build_fold_table()
_SPACE_RE = re.compile(r"\s+")


def nfc(text: str) -> str:
    return unicodedata.normalize("NFC", text)


def lower_keep_len(text: str) -> str:
    """Lower-case without changing the length (keeps span alignment)."""
    out = text.lower()
    if len(out) == len(text):
        return out
    return "".join(c.lower() if len(c.lower()) == 1 else c for c in text)


def fold(text: str) -> str:
    """Remove Vietnamese diacritics; length-preserving for NFC input."""
    return text.translate(_FOLD)


def normalize(text: str) -> str:
    """Matching key: NFC, lower-case, no diacritics, single spaces, no surrounding punctuation."""
    s = fold(lower_keep_len(nfc(text)))
    s = re.sub(r"[^\w\s]", " ", s)
    return _SPACE_RE.sub(" ", s).strip()


def cache_key(text: str) -> str:
    """Normalized text for caches/replay fixtures (keeps diacritics, collapses case and spaces)."""
    return _SPACE_RE.sub(" ", lower_keep_len(nfc(text))).strip()


def has_vietnamese_marks(text: str) -> bool:
    low = lower_keep_len(nfc(text))
    return low != fold(low)


def contains_phrase(haystack_norm: str, needle_norm: str) -> bool:
    """Whole-word phrase match on normalized strings."""
    if not needle_norm:
        return False
    return re.search(rf"(?<!\w){re.escape(needle_norm)}(?!\w)", haystack_norm) is not None


def format_vnd(amount: int) -> str:
    """32000 -> '32.000đ' (Vietnamese thousands separator)."""
    sign = "-" if amount < 0 else ""
    return f"{sign}{abs(amount):,}".replace(",", ".") + "đ"
