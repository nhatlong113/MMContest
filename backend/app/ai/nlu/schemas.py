"""H1 / H2 output contracts (SYSTEM_DESIGN.md §7.2, §7.3).

Validation rules (§7.2 "Kiểm tra sau LLM", applied to LLM output *and* to the rule parser):
money must be 0 < x ≤ 5.000.000, ``people`` 1–10, allergens from the fixed catalogue, days mon…fri.
An out-of-range value is not an error: it becomes ``null``, its field name is appended to
``missing_fields`` and the intent ``needs_clarification``. Only a wrong *type* is a schema error.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal, get_args

from pydantic import BaseModel, ConfigDict, Field, computed_field, model_validator

from app.ai.nlu.text import format_vnd, normalize

Screen = Literal["meal_plan", "same_day", "golden_hour"]
MerchantContext = Literal["ingredient_stock", "afternoon_16h", "end_of_day"]
Weekday = Literal["mon", "tue", "wed", "thu", "fri"]
AllergenId = Literal["dau_phong", "hai_san", "sua", "trung", "gluten", "dau_nanh"]
CategoryId = Literal["com", "bun_pho", "banh_mi", "xoi", "do_uong"]

WEEKDAYS: tuple[str, ...] = get_args(Weekday)
ALLERGEN_IDS: tuple[str, ...] = get_args(AllergenId)
CATEGORY_IDS: tuple[str, ...] = get_args(CategoryId)

MONEY_MIN_EXCLUSIVE = 0
MONEY_MAX = 5_000_000
PEOPLE_MIN, PEOPLE_MAX = 1, 10
MAX_KEYWORDS = 10
MAX_KEYWORD_LEN = 40

ALLERGEN_LABELS: dict[str, str] = {
    "dau_phong": "đậu phộng",
    "hai_san": "hải sản",
    "sua": "sữa",
    "trung": "trứng",
    "gluten": "gluten",
    "dau_nanh": "đậu nành",
}

# Lenient mapping for LLM output that names an allergen instead of using its id (normalized keys).
_ALLERGEN_SYNONYMS: dict[str, str] = {
    **{a: a for a in ALLERGEN_IDS},
    "dau phong": "dau_phong",
    "lac": "dau_phong",
    "peanut": "dau_phong",
    "hai san": "hai_san",
    "seafood": "hai_san",
    "sua bo": "sua",
    "milk": "sua",
    "dairy": "sua",
    "egg": "trung",
    "trung ga": "trung",
    "dau nanh": "dau_nanh",
    "soy": "dau_nanh",
    "wheat": "gluten",
}

_WEEKDAY_SYNONYMS: dict[str, str] = {
    **{d: d for d in WEEKDAYS},
    "sat": "sat",
    "sun": "sun",
    "monday": "mon",
    "tuesday": "tue",
    "wednesday": "wed",
    "thursday": "thu",
    "friday": "fri",
    "saturday": "sat",
    "sunday": "sun",
}

# Field names that may appear in ``missing_fields``.
KNOWN_FIELDS: tuple[str, ...] = (
    "budget_per_meal_vnd",
    "budget_total_vnd",
    "people",
    "days",
    "must.exclude_allergens",
)


def _as_int(value: Any) -> int | None:
    """Integral numbers only (bool excluded); anything else is left to Pydantic's type check."""
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float) and value.is_integer():
        return int(value)
    return None


def _clean_words(values: Any) -> Any:
    if not isinstance(values, list):
        return values
    out: list[str] = []
    seen: set[str] = set()
    for v in values:
        if not isinstance(v, str):
            return values  # let Pydantic report the type error
        w = " ".join(v.split()).strip(" .,;:!?\"'")[:MAX_KEYWORD_LEN]
        key = normalize(w)
        if w and key not in seen:
            seen.add(key)
            out.append(w)
    return out[:MAX_KEYWORDS]


class Must(BaseModel):
    model_config = ConfigDict(extra="ignore")

    not_spicy: bool | None = None
    vegetarian: bool | None = None
    exclude_allergens: list[AllergenId] = Field(default_factory=list)


class Prefer(BaseModel):
    model_config = ConfigDict(extra="ignore")

    keywords: list[str] = Field(default_factory=list)
    categories: list[CategoryId] = Field(default_factory=list)
    near: bool = False


class BuyerIntent(BaseModel):
    """H1 output (§7.2 schema). ``needs_clarification`` is derived, never sent by the LLM."""

    model_config = ConfigDict(extra="ignore")

    people: int | None = None
    budget_total_vnd: int | None = None
    budget_per_meal_vnd: int | None = None
    days: list[Weekday] | None = None
    must: Must = Field(default_factory=Must)
    prefer: Prefer = Field(default_factory=Prefer)
    avoid_keywords: list[str] = Field(default_factory=list)
    variety: Literal["no_repeat_plan"] | None = None
    missing_fields: list[str] = Field(default_factory=list)
    clarification_question: str | None = None

    @computed_field  # type: ignore[prop-decorator]
    @property
    def needs_clarification(self) -> bool:
        return bool(self.missing_fields) or self.clarification_question is not None

    def has_content(self) -> bool:
        """True when anything at all was extracted (used to detect 'không hiểu')."""
        return any(
            (
                self.people is not None,
                self.budget_total_vnd is not None,
                self.budget_per_meal_vnd is not None,
                self.days is not None,
                self.must.not_spicy is not None,
                self.must.vegetarian is not None,
                bool(self.must.exclude_allergens),
                bool(self.prefer.keywords),
                bool(self.prefer.categories),
                self.prefer.near,
                bool(self.avoid_keywords),
                self.variety is not None,
                bool(self.missing_fields),
            )
        )

    @model_validator(mode="before")
    @classmethod
    def _out_of_range_to_null(cls, data: Any) -> Any:
        if not isinstance(data, dict):
            return data
        data = dict(data)
        missing_raw = data.get("missing_fields")
        missing: list[str] = (
            [m for m in missing_raw if isinstance(m, str)] if isinstance(missing_raw, list) else []
        )

        def flag(name: str) -> None:
            if name not in missing:
                missing.append(name)

        for name in ("budget_total_vnd", "budget_per_meal_vnd"):
            value = data.get(name)
            iv = _as_int(value)
            if iv is not None:
                if MONEY_MIN_EXCLUSIVE < iv <= MONEY_MAX:
                    data[name] = iv
                else:
                    data[name] = None
                    flag(name)

        iv = _as_int(data.get("people"))
        if iv is not None:
            if PEOPLE_MIN <= iv <= PEOPLE_MAX:
                data["people"] = iv
            else:
                data["people"] = None
                flag("people")

        days = data.get("days")
        if isinstance(days, list):
            mapped: list[str] = []
            invalid = False
            for d in days:
                if not isinstance(d, str):
                    return data  # type error → schema failure
                m = _WEEKDAY_SYNONYMS.get(d.strip().lower())
                if m in WEEKDAYS:
                    if m not in mapped:
                        mapped.append(m)
                else:
                    invalid = True
            if invalid:
                data["days"] = None
                flag("days")
            else:
                data["days"] = sorted(mapped, key=WEEKDAYS.index) or None

        must = data.get("must")
        if isinstance(must, dict):
            must = dict(must)
            allergens = must.get("exclude_allergens")
            if isinstance(allergens, list):
                kept: list[str] = []
                for a in allergens:
                    if not isinstance(a, str):
                        return data
                    aid = _ALLERGEN_SYNONYMS.get(normalize(a)) or _ALLERGEN_SYNONYMS.get(a.strip().lower())
                    if aid is None:
                        flag("must.exclude_allergens")
                    elif aid not in kept:
                        kept.append(aid)
                must["exclude_allergens"] = kept
            data["must"] = must

        prefer = data.get("prefer")
        if isinstance(prefer, dict):
            prefer = dict(prefer)
            cats = prefer.get("categories")
            if isinstance(cats, list):
                prefer["categories"] = list(dict.fromkeys(c for c in cats if c in CATEGORY_IDS))
            prefer["keywords"] = _clean_words(prefer.get("keywords", []))
            data["prefer"] = prefer

        data["avoid_keywords"] = _clean_words(data.get("avoid_keywords", []))
        if data.get("variety") not in (None, "no_repeat_plan"):
            data["variety"] = None
        data["missing_fields"] = missing
        data.pop("needs_clarification", None)
        return data


# ----------------------------------------------------------------------------- screen rules
_FIELD_QUESTIONS: dict[str, str] = {
    "budget_per_meal_vnd": "Bạn muốn mỗi bữa khoảng bao nhiêu tiền? Ví dụ: “35k một bữa”.",
    "budget_total_vnd": f"Ngân sách tổng khoảng bao nhiêu (tối đa {format_vnd(MONEY_MAX)})? Ví dụ: “80k cho 2 người”.",
    "people": f"Bạn đặt cho mấy người (từ {PEOPLE_MIN} đến {PEOPLE_MAX})?",
    "days": "Gói bữa trưa chỉ gồm thứ 2 đến thứ 6. Bạn muốn đặt những ngày nào?",
    "must.exclude_allergens": (
        "Hiện hệ thống chỉ lọc được các nhóm dị ứng: "
        + ", ".join(ALLERGEN_LABELS.values())
        + ". Bạn dị ứng nhóm nào trong số này?"
    ),
}
_EXAMPLES: dict[str, str] = {
    "meal_plan": "“Tuần này ăn trưa khoảng 35k một bữa, không cay, đừng lặp món”",
    "same_day": "“Trưa nay ăn cơm khoảng 40k, gần trường”",
    "golden_hour": "“Tối nay 2 người, 80k, không cay”",
}
_FIELD_PRIORITY = ("budget_per_meal_vnd", "people", "budget_total_vnd", "days", "must.exclude_allergens")


def not_understood_question(screen: Screen) -> str:
    return f"Mình chưa hiểu yêu cầu. Bạn thử nói bằng tiếng Việt, ví dụ: {_EXAMPLES[screen]}."


def finalize_intent(
    intent: BuyerIntent, screen: Screen, *, understood: bool
) -> tuple[BuyerIntent, tuple[str, ...]]:
    """Apply the per-screen required fields and defaults (§7.2) and build the clarification question.

    The question is always produced from templates (BR-21), never taken from the LLM.
    Returns the final intent and notes for ``RunMeta.notes``.
    """
    notes: list[str] = []
    data = intent.model_dump(exclude={"needs_clarification"})
    missing = [m for m in data["missing_fields"] if m in KNOWN_FIELDS and _value_of(data, m) in (None, [])]
    if "must.exclude_allergens" in data["missing_fields"] and "must.exclude_allergens" not in missing:
        missing.append("must.exclude_allergens")  # unknown allergen named (the list may hold valid ones)

    if screen == "meal_plan":
        if data["budget_per_meal_vnd"] is None and "budget_per_meal_vnd" not in missing:
            missing.append("budget_per_meal_vnd")
    elif screen == "same_day":
        if data["budget_per_meal_vnd"] is None:
            notes.append("no_budget_filter")
    else:  # golden_hour
        if data["people"] is None and "people" not in missing:
            data["people"] = 1
            notes.append("people_defaulted_1")
        if (
            data["budget_total_vnd"] is None
            and "budget_total_vnd" not in missing
            and data["budget_per_meal_vnd"] is not None
            and data["people"] is not None
            and data["budget_per_meal_vnd"] * data["people"] <= MONEY_MAX
        ):
            data["budget_total_vnd"] = data["budget_per_meal_vnd"] * data["people"]
            notes.append("budget_total_from_per_meal")
        if data["budget_total_vnd"] is None and "budget_total_vnd" not in missing:
            notes.append("no_budget_limit")

    missing.sort(key=lambda m: _FIELD_PRIORITY.index(m) if m in _FIELD_PRIORITY else len(_FIELD_PRIORITY))
    data["missing_fields"] = missing
    if not understood:
        data["clarification_question"] = not_understood_question(screen)
        notes.append("not_understood")
    elif missing:
        data["clarification_question"] = _FIELD_QUESTIONS[missing[0]]
    else:
        data["clarification_question"] = None
    return BuyerIntent.model_validate(data), tuple(notes)


def _value_of(data: dict[str, Any], dotted: str) -> Any:
    cur: Any = data
    for part in dotted.split("."):
        cur = cur.get(part) if isinstance(cur, dict) else None
    return cur


# ----------------------------------------------------------------------------- H2
@dataclass(frozen=True)
class CatalogEntry:
    """A name the merchant may say: an ingredient (ingredient_stock) or a menu item (portion counts)."""

    entry_id: str
    name: str
    aliases: tuple[str, ...] = ()
    base_unit: str = "cai"  # g | ml | cai — menu items count portions (cai)


class ExtractedItem(BaseModel):
    """One ``name + quantity`` pair as said (LLM or rule extraction, before matching/conversion)."""

    model_config = ConfigDict(extra="ignore")

    raw_name: str = Field(min_length=1, max_length=80)
    quantity: float | None = None
    unit_raw: str | None = Field(default=None, max_length=20)


class MerchantExtraction(BaseModel):
    model_config = ConfigDict(extra="ignore")

    items: list[ExtractedItem] = Field(default_factory=list, max_length=30)
    unmatched: list[str] = Field(default_factory=list, max_length=30)


ItemIssue = Literal[
    "name_unmatched",
    "name_ambiguous",
    "quantity_missing",
    "quantity_negative",
    "quantity_not_integer",
    "quantity_too_large",
    "unit_missing",
    "unit_mismatch",
    "unit_needs_size",
    "unit_unknown",
]

QUANTITY_BASE_MAX = 10_000_000  # 10 t / 10 000 l / 10 million pieces: anything above is a parse error


class UtteranceItem(BaseModel):
    """§7.3 item. ``issue``/``question``/``suggestions`` tell the UI what to ask (Q5: always confirmed)."""

    model_config = ConfigDict(extra="ignore")

    raw_name: str
    matched_id: str | None = None
    match_score: float | None = None  # 1.0 alias exact; raw E5 cosine of the top-1 otherwise
    quantity: float | None = None
    unit_raw: str | None = None
    quantity_base: int | None = None
    issue: ItemIssue | None = None
    question: str | None = None
    suggestions: list[str] = Field(default_factory=list)  # catalogue ids to choose from

    @model_validator(mode="after")
    def _base_quantity_in_range(self) -> UtteranceItem:
        if self.quantity_base is not None and (
            self.matched_id is None or not 0 <= self.quantity_base <= QUANTITY_BASE_MAX
        ):
            self.quantity_base = None
            if self.issue is None:
                self.issue = "quantity_too_large" if self.matched_id is not None else "name_unmatched"
        return self


class MerchantUtterance(BaseModel):
    """H2 output (§7.3): ``unmatched`` holds fragments that could not be read as ``name + quantity``."""

    model_config = ConfigDict(extra="ignore")

    items: list[UtteranceItem] = Field(default_factory=list)
    unmatched: list[str] = Field(default_factory=list)
    needs_confirmation: Literal[True] = True
