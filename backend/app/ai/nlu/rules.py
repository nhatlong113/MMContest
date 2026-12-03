"""Deterministic Vietnamese rule parser — the fallback for H1 and H2 (SYSTEM_DESIGN.md §7.2, §7.3).

Works with or without diacritics ("không cay" / "khong cay" / "ko cay"). Every regex runs on the
*folded* text (diacritics removed, same length), and ambiguous words are checked against the original
spelling when the user typed diacritics ("chạy" is not "chay", "cả" is not "cá", "tầm" is not "tám").
Extractors consume the spans they use so that later extractors do not read them again.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from app.ai.nlu.schemas import (
    BuyerIntent,
    ExtractedItem,
    MerchantContext,
    MerchantExtraction,
    Screen,
)
from app.ai.nlu.text import fold, lower_keep_len, nfc

RULES_VERSION = "rules-v1"


# ============================================================================ text with a consume mask
class _Text:
    def __init__(self, text: str) -> None:
        self.orig = nfc(text)
        self.low = lower_keep_len(self.orig)
        self.asc = fold(self.low)
        self._live = list(self.asc)

    @property
    def live(self) -> str:
        return "".join(self._live)

    def intact(self, start: int, end: int) -> bool:
        """No character of the span has been consumed yet."""
        return self.live[start:end] == self.asc[start:end]

    def consume(self, start: int, end: int) -> None:
        for i in range(start, end):
            self._live[i] = " "

    def spelled(self, start: int, end: int, *canonical: str, ascii_ok: bool = True) -> bool:
        """The span is written as one of ``canonical`` or (if ``ascii_ok``) without any diacritics."""
        seg = self.low[start:end]
        return seg in canonical or (ascii_ok and seg == self.asc[start:end])


@dataclass(frozen=True)
class _Tok:
    text: str  # folded
    start: int
    end: int


_TOKEN_RE = re.compile(r"(?<![\w-])-\d+(?:[.,]\d+)*|\d+(?:[.,]\d+)*|[a-z]+|[^\sa-z\d]")


def _tokens(live: str) -> list[_Tok]:
    return [_Tok(m.group(), m.start(), m.end()) for m in _TOKEN_RE.finditer(live)]


# ============================================================================ numbers
_UNITS: dict[str, tuple[int, tuple[str, ...]]] = {
    # folded → (value, accepted spellings with diacritics)
    "mot": (1, ("một", "mốt")),
    "hai": (2, ("hai",)),
    "ba": (3, ("ba",)),
    "bon": (4, ("bốn",)),
    "tu": (4, ("tư",)),
    "nam": (5, ("năm",)),
    "lam": (5, ("lăm",)),
    "sau": (6, ("sáu",)),
    "bay": (7, ("bảy", "bẩy")),
    "tam": (8, ("tám",)),
    "chin": (9, ("chín",)),
}
_TENS = ("mười", "mươi")
_HUNDRED = ("trăm",)
_NUMBER_WORDS = {*_UNITS, "muoi", "tram", "linh", "le"}


def parse_decimal(token: str) -> Decimal | None:
    """'35' → 35, '1,5' / '1.5' → 1.5, '50.000' / '1.500.000' / '50,000' → thousands groups."""
    neg = token.startswith("-")
    body = token[1:] if neg else token
    parts = re.split(r"[.,]", body)
    try:
        if len(parts) == 1:
            value = Decimal(body)
        elif parts[0] != "0" and all(len(p) == 3 for p in parts[1:]):
            value = Decimal("".join(parts))
        elif len(parts) == 2:
            value = Decimal(f"{parts[0]}.{parts[1]}")
        else:
            return None
    except InvalidOperation:
        return None
    return -value if neg else value


def _word_value(t: _Text, toks: list[_Tok]) -> int | None:
    """Vietnamese number words: 'hai', 'mười lăm', 'ba mươi lăm', 'hai trăm', 'một trăm linh năm'."""
    words = [x.text for x in toks]
    for x in toks:
        if x.text in _UNITS:
            ok = t.spelled(x.start, x.end, *_UNITS[x.text][1])
        elif x.text == "muoi":
            ok = t.spelled(x.start, x.end, *_TENS)
        elif x.text == "tram":
            ok = t.spelled(x.start, x.end, *_HUNDRED)
        elif x.text in ("linh", "le"):
            ok = t.spelled(x.start, x.end, "linh", "lẻ")
        else:
            ok = False
        if not ok:
            return None

    def unit(w: str, *, after_tens: bool) -> int | None:
        if w == "lam":
            return 5 if after_tens else None
        if w == "tu" and not after_tens:
            return 4
        return _UNITS[w][0] if w in _UNITS else None

    i, n, total = 0, len(words), 0
    if n == 0:
        return None
    if n >= 2 and words[1] == "tram":
        u = unit(words[0], after_tens=False)
        if u is None:
            return None
        total, i = u * 100, 2
        if i < n and words[i] in ("linh", "le"):
            if i + 1 < n and (u2 := unit(words[i + 1], after_tens=False)) is not None:
                return total + u2 if i + 2 == n else None
            return None
    if i < n and words[i] == "muoi":
        total += 10
        i += 1
        if i < n and (u := unit(words[i], after_tens=True)) is not None:
            total += u
            i += 1
    elif i + 1 < n and words[i + 1] == "muoi":
        u = unit(words[i], after_tens=False)
        if u is None or u < 2:
            return None
        total += u * 10
        i += 2
        if i < n and (u2 := unit(words[i], after_tens=True)) is not None:
            total += u2
            i += 1
    elif i < n and (u := unit(words[i], after_tens=False)) is not None:
        total += u
        i += 1
    return total if i == n and total > 0 else None


def _number_ending_at(t: _Text, toks: list[_Tok], j: int) -> tuple[Decimal, int] | None:
    """Number expression whose last token is ``toks[j]``; returns (value, index of its first token)."""
    if j < 0:
        return None
    tok = toks[j]
    if tok.text[0] in "-0123456789":
        value = parse_decimal(tok.text)
        return (value, j) if value is not None else None
    if tok.text not in _NUMBER_WORDS:
        return None
    for length in range(min(4, j + 1), 0, -1):
        chunk = toks[j - length + 1 : j + 1]
        if any(c.text not in _NUMBER_WORDS for c in chunk):
            continue
        if any(chunk[k + 1].start - chunk[k].end > 2 for k in range(len(chunk) - 1)):
            continue
        val = _word_value(t, chunk)
        if val is not None:
            return Decimal(val), j - length + 1
    return None


def _number_starting_at(t: _Text, toks: list[_Tok], i: int) -> tuple[Decimal, int] | None:
    """Number expression whose first token is ``toks[i]``; returns (value, index after it)."""
    if i >= len(toks):
        return None
    tok = toks[i]
    if tok.text[0] in "-0123456789":
        value = parse_decimal(tok.text)
        return (value, i + 1) if value is not None else None
    for length in range(min(4, len(toks) - i), 0, -1):
        chunk = toks[i : i + length]
        if any(c.text not in _NUMBER_WORDS for c in chunk):
            continue
        val = _word_value(t, chunk)
        if val is not None:
            return Decimal(val), i + length
    return None


# ============================================================================ lexicons
def _lex(*words: str) -> list[tuple[str, str]]:
    """(folded, canonical) pairs, longest first."""
    pairs = {(fold(w), w) for w in words}
    return sorted(pairs, key=lambda p: (-len(p[0]), p[0]))


FOOD_WORDS = _lex(
    "cơm tấm", "cơm gà", "cơm chiên", "cơm sườn", "cơm rang", "cơm văn phòng", "cơm cháy", "cơm trộn",
    "bánh mì", "bánh cuốn", "bánh xèo", "bánh canh", "bánh bao", "bánh ướt", "bún bò", "bún chả",
    "bún riêu", "bún thịt nướng", "bún đậu", "bún mắm", "bún cá", "phở bò", "phở gà", "hủ tiếu", "mì quảng",
    "mì xào", "cháo lòng", "xôi gà", "xôi mặn", "xôi xéo", "gà rán", "gà nướng", "gà luộc", "thịt kho",
    "cá kho", "canh chua", "chả giò", "nem nướng", "gỏi cuốn", "đậu hũ", "đậu phụ", "cà phê", "trà sữa",
    "trà đá", "nước ép", "sinh tố", "nước mía", "sữa đậu nành", "hải sản", "thịt bò", "thịt heo",
    "thịt gà", "thịt nướng", "sườn nướng", "bì chả", "rau củ", "salad",
    "cơm", "bún", "phở", "mì", "miến", "xôi", "cháo", "bánh", "gà", "bò", "heo", "lợn", "sườn", "chả", "bì",
    "trứng", "cá", "tôm", "mực", "cua", "thịt", "rau", "canh", "nướng", "chiên", "xào", "kho", "luộc",
    "hấp", "gỏi", "nem", "lẩu", "chè", "trà", "cay",
)  # fmt: skip
# Single syllables too ambiguous when typed without diacritics ("ca" = cá/cả/ca, "cua" = cua/của…).
_ASCII_AMBIGUOUS = {
    "ca",
    "cua",
    "bi",
    "cha",
    "kho",
    "canh",
    "chao",
    "goi",
    "lau",
    "trung",
    "che",
    "tra",
    "cay",
}

DISH_BASES = {"com", "bun", "pho", "mi", "xoi", "banh", "chao", "hu tieu", "mien"}

CATEGORY_PHRASES: list[tuple[str, str]] = [
    *[(w, "do_uong") for w in ("đồ uống", "thức uống", "nước uống", "nước giải khát")],
    ("món nước", "bun_pho"),
]

ALLERGEN_TERMS = _lex(
    "đậu phộng", "lạc", "hải sản", "tôm", "cua", "mực", "ghẹ", "sò", "ốc", "nghêu", "hến", "hàu", "cá",
    "sữa", "sữa bò", "lactose", "phô mai", "trứng", "gluten", "lúa mì", "bột mì", "đậu nành", "đậu hũ",
    "đậu phụ", "tàu hũ", "nước tương",
)  # fmt: skip
_ALLERGEN_OF: dict[str, str] = {
    **dict.fromkeys(("dau phong", "lac"), "dau_phong"),
    **dict.fromkeys(
        ("hai san", "tom", "cua", "muc", "ghe", "so", "oc", "ngheu", "hen", "hau", "ca"), "hai_san"
    ),
    **dict.fromkeys(("sua", "sua bo", "lactose", "pho mai"), "sua"),
    "trung": "trung",
    **dict.fromkeys(("gluten", "lua mi", "bot mi"), "gluten"),
    **dict.fromkeys(("dau nanh", "dau hu", "dau phu", "tau hu", "nuoc tuong"), "dau_nanh"),
}

_NEG = r"(?:khong|ko|k|kh|hong|hok|khum|hem|chang)"
_DELIM = r"[.;!?\n]"


def _find_lexicon(
    t: _Text, lexicon: list[tuple[str, str]], *, consume: bool = True
) -> list[tuple[str, int, int]]:
    """Find lexicon words in the live text (longest first); returns (canonical, start, end)."""
    found: list[tuple[str, int, int]] = []
    for folded, canonical in lexicon:
        for m in re.finditer(rf"(?<![a-z0-9]){re.escape(folded)}(?![a-z0-9])", t.live):
            s, e = m.start(), m.end()
            seg_low, seg_asc = t.low[s:e], t.asc[s:e]
            if seg_low == canonical or (seg_low == seg_asc and folded not in _ASCII_AMBIGUOUS):
                found.append((canonical, s, e))
                if consume:
                    t.consume(s, e)
    found.sort(key=lambda f: f[1])
    return found


# ============================================================================ H1 extractors
_DAY_OF = {
    "2": "mon", "3": "tue", "4": "wed", "5": "thu", "6": "fri", "7": "sat",
    "hai": "mon", "ba": "tue", "tu": "wed", "nam": "thu", "sau": "fri", "bay": "sat",
}  # fmt: skip
_DAY_SPELL = {
    "hai": ("hai",),
    "ba": ("ba",),
    "tu": ("tư",),
    "nam": ("năm",),
    "sau": ("sáu",),
    "bay": ("bảy", "bẩy"),
}
_DAY_TOKEN = r"(?:thu\s+|thu(?=\d)|t(?=\d))(?P<d>[2-7]|hai|ba|tu|nam|sau|bay)(?![a-z0-9])"
_DAY_NEXT = re.compile(
    r"\s*(?P<conn>,|&|/|va|hoac|den|toi|-|–|~|->)\s*(?:(?:thu\s+|thu(?=\d)|t(?=\d)))?(?P<d>[2-7]|hai|ba|tu|nam|sau|bay)"
    r"(?![a-z0-9])(?!\s*(?:nguoi|ng|dua|k|nghin|ngan|suat|phan|mon|bua|ngay)(?![a-z]))"
)
_DAY_EXCLUDE = re.compile(r"(?:tru|ngoai tru|bo|nghi|khong an|tru ra)\s*$")
_WEEK = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")


def _day_ok(t: _Text, m: re.Match[str]) -> bool:
    d = m.group("d")
    if d in _DAY_SPELL and not t.spelled(m.start("d"), m.end("d"), *_DAY_SPELL[d]):
        return False
    th = re.search(r"thu", t.asc[m.start() : m.start("d")])
    return th is None or t.spelled(m.start() + th.start(), m.start() + th.end(), "thứ")  # not "thử"


def _extract_days(t: _Text) -> list[str] | None:
    days: list[str] = []
    excluded: list[str] = []
    for m in list(re.finditer(rf"(?<![a-z0-9]){_DAY_TOKEN}", t.live)):
        if not t.intact(m.start(), m.end()) or not _day_ok(t, m):
            continue  # already consumed or misspelled ("thử 2 món")
        group = [_DAY_OF[m.group("d")]]
        end = m.end()
        while nm := _DAY_NEXT.match(t.live, end):
            if not _day_ok(t, nm):
                break
            d = _DAY_OF[nm.group("d")]
            if nm.group("conn") in ("den", "toi", "-", "–", "~", "->") and group[-1] in _WEEK and d in _WEEK:
                a, b = _WEEK.index(group[-1]), _WEEK.index(d)
                group.extend(_WEEK[k] for k in range(a + 1, b + 1))
            else:
                group.append(d)
            end = nm.end()
        before = t.live[max(0, m.start() - 12) : m.start()]
        (excluded if _DAY_EXCLUDE.search(before) else days).extend(group)
        t.consume(m.start(), end)
    for m in re.finditer(r"(?<![a-z0-9])(?:chu nhat|cn)(?![a-z])", t.live):
        before = t.live[max(0, m.start() - 12) : m.start()]
        (excluded if _DAY_EXCLUDE.search(before) else days).append("sun")
        t.consume(m.start(), m.end())
    if excluded and not days:
        days = [d for d in _WEEK[:5] if d not in excluded]
    return list(dict.fromkeys(days)) or None


_VARIETY_RES = [
    re.compile(
        rf"(?<![a-z0-9]){_NEG}\s+(?:(?:an|thich|muon)\s+)?(?:lap|trung)(?:\s+lai)?(?:\s+mon)?(?![a-z])"
    ),
    re.compile(r"(?<![a-z0-9])(?:dung|tranh|khoi)\s+(?:an\s+)?(?:lap|trung)(?:\s+lai)?(?:\s+mon)?(?![a-z])"),
    re.compile(
        r"(?<![a-z0-9])(?:moi|hang)\s+(?:ngay|bua)\s+(?:(?:mot|1)\s+)?mon\s+khac(?:\s+nhau)?(?![a-z])"
    ),
    re.compile(r"(?<![a-z0-9])(?:doi\s+mon|mon\s+khac\s+nhau|khac\s+mon|da\s+dang\s+mon|da\s+dang)(?![a-z])"),
]


def _extract_variety(t: _Text) -> str | None:
    found = False
    for rx in _VARIETY_RES:
        for m in list(rx.finditer(t.live)):
            seg = t.live[m.start() : m.end()]
            km = re.search(r"(?<![a-z0-9])(lap|trung)(?![a-z])", seg)
            if km:
                ks, ke = m.start() + km.start(), m.start() + km.end()
                word = km.group(1)
                if word == "trung":
                    if not t.spelled(ks, ke, "trùng", ascii_ok=False) and not (
                        t.low[ks:ke] == "trung" and re.search(r"(lai|mon)$", seg)
                    ):
                        continue  # "không trứng" is about eggs
                elif not t.spelled(ks, ke, "lặp"):
                    continue
            t.consume(m.start(), m.end())
            found = True
    return "no_repeat_plan" if found else None


_NOT_SPICY_RE = re.compile(
    rf"(?<![a-z0-9])(?:{_NEG}|dung|khoi|kieng|ki|ky|so)\s+"
    r"(?:(?:an|thich|muon|duoc|dc|bo|cho|co|chiu|nhieu)\s+){0,3}(?P<w>cay|ot)(?![a-z])"
)


def _extract_not_spicy(t: _Text) -> bool | None:
    hit: bool | None = None
    for m in list(_NOT_SPICY_RE.finditer(t.live)):
        w = m.group("w")
        if not t.spelled(m.start("w"), m.end("w"), "cay" if w == "cay" else "ớt"):
            continue
        t.consume(m.start(), m.end())
        hit = True
    return hit


def _extract_vegetarian(t: _Text) -> bool | None:
    for m in list(re.finditer(rf"(?<![a-z0-9]){_NEG}\s+(?:an\s+)?chay(?![a-z])", t.live)):
        t.consume(m.start(), m.end())  # "không ăn chay": no constraint
    veg: bool | None = None
    for m in list(re.finditer(r"(?<![a-z0-9])(?P<p>(?:an|do|thuan)\s+)?chay(?![a-z])", t.live)):
        s = m.end() - 4
        if not t.spelled(s, m.end(), "chay"):
            continue  # chạy / cháy / chảy
        t.consume(m.start(), m.end())
        veg = True
    return veg


_ALLERGY_CUE = re.compile(
    rf"(?<![a-z0-9])(?:(?:bi\s+)?di\s+ung|{_NEG}\s+(?:an|uong)\s+(?:duoc|dc))\s+(?:(?:voi|mon|do|cac)\s+)?"
)
_LIST_SEP = re.compile(r"\s*(?:,|&|/|va|voi|hoac|hay)\s*")


def _extract_allergens(t: _Text) -> tuple[list[str], list[str]]:
    """Returns (allergen ids or unknown raw terms, raw unknown terms to avoid)."""
    allergens: list[str] = []
    unknown: list[str] = []
    for cue in list(_ALLERGY_CUE.finditer(t.live)):
        pos = cue.end()
        consumed_to = cue.end()
        first = True
        while True:
            if not first:
                sep = _LIST_SEP.match(t.live, pos)
                if not sep:
                    break
                pos = sep.end()
            term = None
            for folded, canonical in ALLERGEN_TERMS:
                e = pos + len(folded)
                if (
                    t.live[pos:e] == folded
                    and not t.live[e : e + 1].isalnum()
                    and t.spelled(pos, e, canonical)
                ):
                    term = folded
                    break
            if term is not None:
                aid = _ALLERGEN_OF[term]
                if aid not in allergens:
                    allergens.append(aid)
                pos += len(term)
                consumed_to = pos
            else:
                # "dị ứng hành": not in the fixed catalogue → raw term (validator flags it, also avoided)
                if not cue.group().startswith(("di", "bi")):
                    break
                kept: list[re.Match[str]] = []
                for w in re.finditer(r"[a-z]+", t.live[pos : pos + 30]):
                    gap = w.start() - (kept[-1].end() if kept else 0)
                    if len(kept) == 2 or gap > 1 or w.group() in _FILLERS or w.group() in _STOP_WORDS:
                        break
                    if w.group() in ("va", "voi", "hoac", "hay"):
                        break
                    kept.append(w)
                if not kept or (not first and kept[0].group() in DISH_BASES):
                    break
                unknown.append(t.low[pos + kept[0].start() : pos + kept[-1].end()])
                pos += kept[-1].end()
                consumed_to = pos
            first = False
        if consumed_to > cue.end():
            t.consume(cue.start(), consumed_to)
    return allergens + unknown, unknown


_NEAR_PLACES = (
    r"day|truong|cong|nha|cty|cong ty|ktx|ky tuc xa|van phong|vp|cho lam|cho|minh|toi|em|lop|"
    r"benh vien|bv|ben xe|quan|toa|khu|duong"
)
_NEAR_RES = [
    re.compile(r"(?<![a-z0-9])di\s+bo(?:\s+(?:duoc|dc|toi|den|ra))?(?![a-z])"),
    re.compile(r"(?<![a-z0-9])quanh\s+day(?![a-z])"),
    re.compile(rf"(?<![a-z0-9])(?:o\s+|cang\s+)?gan(?:\s+(?:{_NEAR_PLACES})(?![a-z]))?(?![a-z])"),
]


def _extract_near(t: _Text) -> bool:
    near = False
    for k, rx in enumerate(_NEAR_RES):
        for m in list(rx.finditer(t.live)):
            if not t.intact(m.start(), m.end()):
                continue  # swallowed by the place tail of an earlier match
            seg = t.live[m.start() : m.end()]
            if k == 2:
                gs = m.start() + seg.index("gan")
                spelled_marked = t.low[gs : gs + 3] == "gần"
                typed_ascii = t.low[gs : gs + 3] == "gan"
                has_context = seg.strip() != "gan"
                if not (spelled_marked or (typed_ascii and has_context)):
                    continue  # "gan" (liver) without a place word
            elif k == 0 and not t.spelled(m.start() + seg.index("bo"), m.start() + seg.index("bo") + 2, "bộ"):
                continue
            end = m.end()
            # swallow a short place tail ("gần cổng B", "gần trường ĐH") so it is not read as food
            for _ in range(3):
                tm = re.match(r"\s+([a-z0-9]+)(?![a-z0-9])", t.live[end:])
                if not tm or any(tm.group(1) == f for f, _c in FOOD_WORDS) or tm.group(1).isdigit():
                    break
                if re.fullmatch(rf"{_NEG}|an|thich|muon|gia|tam|khoang|di|va", tm.group(1)):
                    break
                end += tm.end()
            t.consume(m.start(), end)
            near = True
    return near


# ----------------------------------------------------------------------------- money & people
_MONEY_UNITS: dict[str, int] = {
    "k": 1000, "ka": 1000, "nghin": 1000, "ngan": 1000, "ngin": 1000, "canh": 1000,
    "chuc": 10_000, "xi": 100_000, "tram": 100_000,
    "tr": 1_000_000, "trieu": 1_000_000, "cu": 1_000_000,
    "d": 1, "dong": 1, "vnd": 1,
}  # fmt: skip
_MONEY_SPELL = {"canh": ("cành",), "xi": ("xị",), "cu": ("củ",), "tram": ("trăm",), "chuc": ("chục",)}
_PER_AFTER = re.compile(
    r"\s*(?:/|(?:mot|1|moi|cho\s+moi|cho\s+1|cho\s+mot)\s+)\s*(?:bua|suat|phan|nguoi|ng|mon|ngay|dia|to|hop)(?![a-z])"
)
_PER_BEFORE = re.compile(
    r"(?:moi|1|mot)\s+(?:bua|suat|phan|nguoi|mon|ngay)(?:\s+(?:trua|toi))?\s*"
    r"(?:(?:khoang|tam|chung|co|duoi|toi\s+da|max|la|het|:)\s*)?$"
)
_TOTAL_AFTER = re.compile(
    r"\s*(?:cho\s+(?:ca\s+)?(?:\d+|[a-z]+(?:\s+[a-z]+)?)\s+(?:nguoi|ng|dua|ban|suat|phan|mang)|tong|tat\s+ca|ca\s+nhom)(?![a-z])"
)
_TOTAL_BEFORE = re.compile(
    r"(?:tong(?:\s+cong)?|tat\s+ca|ca\s+nhom|tong\s+tien)\s*(?:(?:la|khoang|tam|:)\s*)?$"
)
_MONEY_CUE_BEFORE = re.compile(
    r"(?:khoang|tam|chung|co|duoi|toi\s+da|khong\s+qua|max|ngan\s+sach|budget|gia|tien|het|<=?)\s*$"
)
_NOT_MONEY_NEXT = {
    "nguoi", "ng", "dua", "ban", "suat", "phan", "mang", "mon", "ngay", "phut", "gio", "tuoi", "km", "m", "lan",
    "bua", "thang", "khau",
}  # fmt: skip
_RANGE_CONN = re.compile(r"^\s*(?:-|–|~|den|toi)\s*$")


@dataclass
class _Amount:
    value: int
    start: int
    end: int
    kind: str | None  # per_meal | total | None


def _money_at(t: _Text, toks: list[_Tok], j: int) -> tuple[Decimal, int, int] | None:
    """Amount whose unit token is toks[j] (or a bare large number at j): (vnd, first_tok, last_tok)."""
    tok = toks[j]
    if tok.text in _MONEY_UNITS:
        if tok.text in _MONEY_SPELL and not t.spelled(tok.start, tok.end, *_MONEY_SPELL[tok.text]):
            return None
        num = _number_ending_at(t, toks, j - 1)
        if num is None:
            return None
        value, first = num
        if toks[j - 1].text[0].isdigit() and tok.start - toks[j - 1].end > 1:
            return None  # "35   k" too far apart
        mult = _MONEY_UNITS[tok.text]
        last = j
        # "1tr2" = 1.2 million, "35k5" is not supported
        if tok.text in ("tr", "trieu", "cu") and j + 1 < len(toks) and re.fullmatch(r"\d", toks[j + 1].text):
            value += Decimal(toks[j + 1].text) / 10
            last = j + 1
        # "hai trăm nghìn", "một trăm năm mươi nghìn": tram is part of the number, not the unit
        if (
            tok.text == "tram"
            and j + 1 < len(toks)
            and toks[j + 1].text in {*_NUMBER_WORDS, "nghin", "ngan", "k"}
        ):
            return None
        return value * mult, first, last
    if tok.text[0].isdigit():
        value_d = parse_decimal(tok.text)
        if value_d is None:
            return None
        if value_d >= 1000:
            return value_d, j, j
        before = t.live[max(0, tok.start - 16) : tok.start]
        nxt = toks[j + 1].text if j + 1 < len(toks) else ""
        if 10 <= value_d < 1000 and _MONEY_CUE_BEFORE.search(before) and nxt not in _NOT_MONEY_NEXT:
            return value_d * 1000, j, j
    return None


def _extract_money(t: _Text) -> list[_Amount]:
    toks = _tokens(t.live)
    raw: list[tuple[Decimal, int, int]] = []
    used: set[int] = set()
    for j in range(len(toks)):
        if j in used:
            continue
        hit = _money_at(t, toks, j)
        if hit is None:
            continue
        value, first, last = hit
        if any(k in used for k in range(first, last + 1)):
            continue
        used.update(range(first, last + 1))
        raw.append((value, toks[first].start, toks[last].end))
    raw.sort(key=lambda r: r[1])
    amounts: list[_Amount] = []
    for value, s, e in raw:
        amounts.append(_Amount(int(value.to_integral_value(rounding=ROUND_HALF_UP)), s, e, None))
    merged: list[_Amount] = []  # "30k-40k", "từ 30k đến 40k" → one amount, the upper bound
    for a in amounts:
        if merged and _RANGE_CONN.match(t.live[merged[-1].end : a.start]):
            prev = merged.pop()
            a = _Amount(max(prev.value, a.value), prev.start, a.end, None)
        merged.append(a)
    # Range whose first part has no unit: "30-40k" → only "40k" was found; swallow the "30-".
    for a in merged:
        w0 = max(0, a.start - 12)
        lm = re.search(r"(?<![\d.,])\d{1,3}\s*(?:-|–|~|den|toi)\s*$", t.live[w0 : a.start])
        if lm:
            a.start = w0 + lm.start()
    for a in merged:
        after = t.live[a.end : a.end + 30]
        before = t.live[max(0, a.start - 30) : a.start]
        pm = _PER_AFTER.match(after)
        if pm:
            a.kind = "per_meal"
            t.consume(a.end, a.end + pm.end())
        elif _PER_BEFORE.search(before):
            a.kind = "per_meal"
        elif _TOTAL_AFTER.match(after) or _TOTAL_BEFORE.search(before):
            a.kind = "total"
        t.consume(a.start, a.end)
    return merged


_PEOPLE_UNITS = {
    "nguoi": ("người",), "ng": ("ng",), "dua": ("đứa",), "ban": ("bạn",), "suat": ("suất",),
    "phan": ("phần",), "mang": ("mạng",), "thang": ("thằng",), "khau": ("khẩu",),
}  # fmt: skip
_ONE_PERSON = re.compile(r"(?<![a-z0-9])(?:mot\s+minh|1\s+minh|minh\s+toi|minh\s+em|moi\s+minh)(?![a-z])")
_COUPLE = re.compile(r"(?<![a-z0-9])(?:(?:hai|2)\s+)?(?:vo\s+chong|cap\s+doi)(?![a-z])")


def _extract_people(t: _Text) -> int | None:
    toks = _tokens(t.live)
    for j, tok in enumerate(toks):
        if tok.text in _PEOPLE_UNITS and t.spelled(tok.start, tok.end, *_PEOPLE_UNITS[tok.text]):
            num = _number_ending_at(t, toks, j - 1)
            if num is None:
                continue
            value, first = num
            t.consume(toks[first].start, tok.end)
            if value != value.to_integral_value():
                return -1  # "1,5 người" → out of range
            return int(value)
    m = _ONE_PERSON.search(t.live)
    if m:
        t.consume(m.start(), m.end())
        return 1
    m = _COUPLE.search(t.live)
    if m:
        t.consume(m.start(), m.end())
        return 2
    return None


# ----------------------------------------------------------------------------- avoid / keywords
_AVOID_CUE = re.compile(
    rf"(?<![a-z0-9])(?:{_NEG}\s+(?:an|thich|muon\s+an|muon|lay|bo|cho|co|dung|uong)|dung\s+bo|dung\s+cho"
    r"|(?P<v>tranh|kieng|ghet|ngan|so|bo))(?![a-z])\s*"
)
_AVOID_SPELL = {"bo": ("bỏ",), "so": ("sợ",), "ngan": ("ngán",), "ghet": ("ghét",), "tranh": ("tránh",)}
_FILLERS = {
    "do", "mon", "co", "cac", "nhung", "loai", "nhieu", "qua", "lam", "nhe", "nha", "a", "nua", "dau", "gi",
    "chi", "duoc", "dc", "the", "luon", "nhi",
}  # fmt: skip
_STOP_WORDS = {
    "gan", "thich", "muon", "khoang", "tam", "gia", "tien", "cho", "an", "ngay", "tuan", "khong", "ko", "k",
    "kh", "hong", "hok", "khum", "hem", "chang", "dung", "tranh", "kieng", "ghet", "bo", "di", "ung",
}  # fmt: skip
_BARE_AVOID = _lex(
    "hành", "tỏi", "ngò", "rau mùi", "mỡ", "da", "lòng", "nội tạng", "tiêu", "bột ngọt", "mì chính"
)


def _extract_avoid(t: _Text) -> list[str]:
    out: list[str] = []
    for cue in list(_AVOID_CUE.finditer(t.live)):
        if not t.intact(cue.start(), cue.end()):
            continue  # overlaps an already consumed span
        verb = cue.group("v")
        if verb and not t.spelled(cue.start("v"), cue.end("v"), *_AVOID_SPELL.get(verb, (verb,))):
            continue  # "bò" (beef) is not "bỏ", "sò" is not "sợ"
        if verb in ("bo", "so", "ngan") and t.low[cue.start("v") : cue.end("v")] == verb:
            continue  # typed without diacritics: too ambiguous
        pos = cue.end()
        end_consumed = pos
        first = True
        while True:
            if not first:
                sep = _LIST_SEP.match(t.live, pos)
                if not sep:
                    break
                pos = sep.end()
            m = re.match(r"[a-z]+(?:\s+[a-z]+){0,4}", t.live[pos:])
            if not m:
                break
            words = [(w.group(), pos + w.start(), pos + w.end()) for w in re.finditer(r"[a-z]+", m.group())]
            cut = next((k for k, w in enumerate(words) if w[0] in ("va", "voi", "hoac", "hay")), len(words))
            words = words[:cut]
            if not words:
                break
            run_end = words[-1][2]
            kept = [w for w in words if w[0] not in _FILLERS]
            if not kept or kept[0][0] in _STOP_WORDS:
                break
            if not first and (kept[0][0] in DISH_BASES or " ".join(w[0] for w in kept[:2]) in DISH_BASES):
                break
            kept = kept[:2]
            out.append(" ".join(t.low[ws:we] for _w, ws, we in kept))
            end_consumed = run_end
            pos = run_end
            first = False
        if end_consumed > cue.end():
            t.consume(cue.start(), end_consumed)
    # bare "không hành", "ko tỏi", "không trứng"
    for folded, canonical in sorted({*_BARE_AVOID, *FOOD_WORDS}, key=lambda p: (-len(p[0]), p[0])):
        for m in list(re.finditer(rf"(?<![a-z0-9]){_NEG}\s+({re.escape(folded)})(?![a-z])", t.live)):
            if t.spelled(m.start(1), m.end(1), canonical):
                out.append(canonical)
                t.consume(m.start(), m.end())
    return list(dict.fromkeys(out))


# ============================================================================ H1 entry points
_VN_ASCII_WORDS = set(
    """an anh ban bua cho chi com con cua da dang dat de di duoc dc em gan gi gia goi hay hom khong ko
    k la lam mon minh muon mot nay ngay nghin ngon nguoi nha nhe nha re roi tam thi thich toi trua tuan va
    voi xin chao ok oke duoc nhieu it chut nua khoang chay cay bun pho banh mi xoi thit ga bo heo suon
    trung rau nuoc uong dua ban tien mua sang chieu nay mai thu hai ba tu nam sau bay""".split()
)


def looks_vietnamese(text: str) -> bool:
    """Heuristic for 'câu không hiểu được (tiếng nước ngoài, vô nghĩa)' (§7.2)."""
    low = lower_keep_len(nfc(text))
    if re.search(r"[ăâđêôơư]", low) or (low != fold(low) and re.search(r"[a-z]", fold(low))):
        return True
    words = re.findall(r"[a-z]+", low)
    if not words:
        return False
    hits = sum(1 for w in words if w in _VN_ASCII_WORDS)
    return hits / len(words) >= 0.5


def parse_buyer_intent(text: str, screen: Screen) -> BuyerIntent:
    """Rule-based H1. The result is validated (out-of-range → null + missing_fields) but not finalized
    for the screen; the engine applies :func:`app.ai.nlu.schemas.finalize_intent`."""
    t = _Text(text)
    days = _extract_days(t)
    variety = _extract_variety(t)
    not_spicy = _extract_not_spicy(t)
    vegetarian = _extract_vegetarian(t)
    allergens, unknown_allergens = _extract_allergens(t)
    near = _extract_near(t)
    amounts = _extract_money(t)
    people = _extract_people(t)
    avoid = unknown_allergens + _extract_avoid(t)
    categories = [cat for phrase, cat in CATEGORY_PHRASES if _find_lexicon(t, _lex(phrase))]
    keywords = [c for c, _s, _e in _find_lexicon(t, FOOD_WORDS)]

    per_meal: int | None = None
    total: int | None = None
    for a in amounts:
        kind = a.kind or ("total" if screen == "golden_hour" else "per_meal")
        if kind == "per_meal" and per_meal is None:
            per_meal = a.value
        elif kind == "total" and total is None:
            total = a.value

    return BuyerIntent.model_validate(
        {
            "people": people,
            "budget_total_vnd": total,
            "budget_per_meal_vnd": per_meal,
            "days": days,
            "must": {"not_spicy": not_spicy, "vegetarian": vegetarian, "exclude_allergens": allergens},
            "prefer": {"keywords": keywords, "categories": list(dict.fromkeys(categories)), "near": near},
            "avoid_keywords": avoid,
            "variety": variety,
        }
    )


# ============================================================================ H2
_QTY_UNITS = _lex(
    "kg", "kilo", "ki lô", "ký", "kí", "cân", "kgs", "lạng", "g", "gr", "gram", "gam", "l", "lít", "ml",
    "quả", "trái", "cái", "hộp", "suất", "phần", "con", "củ", "miếng", "chiếc", "bó", "gói", "chai", "lon",
    "bịch", "túi", "tô", "dĩa", "đĩa", "chén", "ly", "cốc", "ổ", "cuốn", "cây", "tép", "nhánh",
    "chục", "tá", "vỉ", "khay", "thùng", "két", "bao", "xâu",
)  # fmt: skip
_DECIMAL_TAIL_UNITS = {"kg", "kilo", "ki lo", "ky", "ki", "can", "lit", "l"}
# folded → accepted spellings; stripped at both ends of a name
_H2_FILLERS: dict[str, tuple[str, ...]] = {
    "con": ("còn",), "co": ("có", "cỡ"), "la": ("là",), "duoc": ("được",), "dc": ("đc",),
    "khoang": ("khoảng",), "tam": ("tầm",), "chung": ("chừng",), "nhe": ("nhé",), "nha": ("nha",),
    "a": ("ạ", "à"), "thoi": ("thôi",), "roi": ("rồi",), "o": ("ở",), "du": ("dư",), "thua": ("thừa",),
    "dang": ("đang",), "hien": ("hiện",), "ton": ("tồn",), "nua": ("nữa",), "em": ("em",), "anh": ("anh",),
    "chi": ("chị",), "minh": ("mình",), "quan": ("quán",),
}  # fmt: skip
# stripped only at the start ("chỉ còn 5 ký gạo", "món cơm sườn còn 14")
_H2_LEADING_FILLERS: dict[str, tuple[str, ...]] = {
    "chi": ("chỉ",), "mon": ("món",), "tong": ("tổng",), "cung": ("cũng",), "so": ("số",),
}  # fmt: skip
_H2_PHRASE_FILLERS = re.compile(
    r"(?<![a-z0-9])(?:trong\s+kho|hom\s+nay|hien\s+tai|hien\s+gio|bay\s+gio|tong\s+cong|tat\s+ca|"
    r"so\s+luong|con\s+lai|sang\s+nay|chieu\s+nay|toi\s+nay)(?![a-z0-9])"
)
_SEGMENT_SPLIT = re.compile(r"[;\n!?]|(?<!\d)[.,]|[.,](?!\d)|\s(?:va|voi)\s")


@dataclass
class _Qty:
    value: Decimal
    unit: str | None  # original spelling
    start: int
    end: int


def _unit_at(t: _Text, pos: int) -> tuple[str, int] | None:
    """Unit word starting at ``pos`` (after optional spaces): (folded unit, end)."""
    m = re.match(r"\s*", t.live[pos:])
    s = pos + (m.end() if m else 0)
    for folded, canonical in _QTY_UNITS:
        e = s + len(folded)
        if (
            t.live[s:e] == folded
            and not t.live[e : e + 1].isalnum()
            and (t.spelled(s, e, canonical) or (folded == "ki lo" and t.spelled(s, e, "ki lô")))
        ):
            return folded, e
    return None


def _quantities(t: _Text, seg_start: int, seg_end: int) -> list[_Qty]:
    sub = t.live[:seg_end]
    toks = [x for x in _tokens(sub) if x.start >= seg_start]
    out: list[_Qty] = []
    i = 0
    while i < len(toks):
        tok = toks[i]
        if tok.text == "het" and t.spelled(tok.start, tok.end, "hết"):
            out.append(_Qty(Decimal(0), None, tok.start, tok.end))
            i += 1
            continue
        if tok.text == "nua" and t.spelled(tok.start, tok.end, "nửa"):
            u = _unit_at(t, tok.end)
            if u:
                out.append(_Qty(Decimal("0.5"), t.orig[u[1] - len(u[0]) : u[1]], tok.start, u[1]))
                i = next((k for k, x in enumerate(toks) if x.start >= u[1]), len(toks))
                continue
        negative = tok.text == "am" and t.spelled(tok.start, tok.end, "âm") and i + 1 < len(toks)
        num = _number_starting_at(t, toks, i + 1 if negative else i)
        if num is None:
            i += 1
            continue
        value, nxt = num
        if negative:
            value = -value
        start = tok.start
        end = toks[nxt - 1].end
        unit_txt: str | None = None
        u = _unit_at(t, end)
        if u:
            folded, uend = u
            unit_txt = t.orig[uend - len(folded) : uend]
            end = uend
            rest = t.live[end:seg_end]
            rm = re.match(r"\s*ruoi(?![a-z])", rest)
            if rm and t.spelled(end + rm.end() - 4, end + rm.end(), "rưỡi"):
                value += Decimal("0.5")
                end += rm.end()
            elif folded in _DECIMAL_TAIL_UNITS:
                dm = re.match(r"\s*(\d)(?![\d.,])", rest)
                if dm and _unit_at(t, end + dm.end()) is None:
                    value += Decimal(dm.group(1)) / 10
                    end += dm.end()
        if unit_txt is None and tok.text[0] not in "-0123456789" and _name_words(t, end, seg_end) is not None:
            i += 1  # bare number *words* only at the end ("còn sáu"), never inside names ("ba chỉ")
            continue
        out.append(_Qty(value, unit_txt, start, end))
        i = next((k for k, x in enumerate(toks) if x.start >= end), len(toks))
    return out


def _name_words(t: _Text, start: int, end: int) -> tuple[int, int] | None:
    """Span of the name inside [start, end) after dropping fillers; None if nothing is left."""
    words = [(m.start() + start, m.end() + start) for m in re.finditer(r"[a-z0-9]+", t.live[start:end])]

    def is_filler(span: tuple[int, int], table: dict[str, tuple[str, ...]]) -> bool:
        w = t.asc[span[0] : span[1]]
        return w in table and t.spelled(span[0], span[1], *table[w])

    while words and (is_filler(words[0], _H2_FILLERS) or is_filler(words[0], _H2_LEADING_FILLERS)):
        words.pop(0)
    while words and is_filler(words[-1], _H2_FILLERS):
        words.pop()
    if not words:
        return None
    return words[0][0], words[-1][1]


def _clean_fragment(text: str) -> str:
    return " ".join(text.split()).strip(" .,;:-=")


def parse_merchant_utterance(text: str, context: MerchantContext) -> MerchantExtraction:
    """Rule-based H2 extraction: ``[{raw_name, quantity, unit_raw}]`` + unreadable fragments.

    Units are *not* converted here (the engine converts with the matched entry's base unit).
    ``context`` does not change the extraction; it is accepted for symmetry with the LLM path.
    """
    del context
    t = _Text(text)
    for m in list(_H2_PHRASE_FILLERS.finditer(t.live)):
        t.consume(m.start(), m.end())
    bounds: list[tuple[int, int]] = []
    pos = 0
    for m in _SEGMENT_SPLIT.finditer(t.asc):
        bounds.append((pos, m.start()))
        pos = m.end()
    bounds.append((pos, len(t.asc)))

    items: list[ExtractedItem] = []
    unmatched: list[str] = []
    for s, e in bounds:
        if not t.asc[s:e].strip():
            continue
        qtys = _quantities(t, s, e)
        if not qtys:
            if _name_words(t, s, e):
                unmatched.append(_clean_fragment(t.orig[s:e]))
            continue
        first_name = _name_words(t, s, qtys[0].start)
        qty_first = first_name is None
        pairs: list[tuple[_Qty, tuple[int, int] | None]] = []
        for k, q in enumerate(qtys):
            if qty_first:
                nxt = qtys[k + 1].start if k + 1 < len(qtys) else e
                pairs.append((q, _name_words(t, q.end, nxt)))
            else:
                prev = qtys[k - 1].end if k > 0 else s
                pairs.append((q, _name_words(t, prev, q.start)))
        if not qty_first:
            tail = _name_words(t, qtys[-1].end, e)
            if tail:
                unmatched.append(_clean_fragment(t.orig[tail[0] : tail[1]]))
        for q, name in pairs:
            if name is None:
                unmatched.append(_clean_fragment(t.orig[q.start : q.end]))
                continue
            items.append(
                ExtractedItem(
                    raw_name=_clean_fragment(t.orig[name[0] : name[1]])[:80],
                    quantity=float(q.value),
                    unit_raw=q.unit,
                )
            )
    return MerchantExtraction(items=items, unmatched=[u for u in unmatched if u])
