"""H1/H2 rule parser and validation (SYSTEM_DESIGN.md §7.2, §7.3).

Every H1 case goes through the real fallback path (rules → Pydantic validation → per-screen finalize)
with ``LLM_MODE=off``.
"""

from __future__ import annotations

import random
from typing import Any

import pytest
from pydantic import ValidationError

from app.ai.nlu import rules
from app.ai.nlu.engine import parse_buyer_intent
from app.ai.nlu.matching import convert_quantity
from app.ai.nlu.schemas import ALLERGEN_IDS, CATEGORY_IDS, BuyerIntent, Screen
from app.config import Settings
from app.domain.enums import ALLERGENS, Category

OFF = Settings(llm_mode="off", gemini_api_key="")


def h1(text: str, screen: Screen = "meal_plan") -> BuyerIntent:
    intent, meta = parse_buyer_intent(text, screen, settings=OFF)
    assert meta.fallback_used and meta.module == "H1"
    return intent


def _get(intent: BuyerIntent, dotted: str) -> Any:
    cur: Any = intent
    for part in dotted.split("."):
        cur = getattr(cur, part)
    return cur


# ----------------------------------------------------------------------------- H1 table
H1_CASES: list[tuple[str, Screen, dict[str, Any]]] = [
    # spec examples (§7.2, UC-B01, UC-B04)
    (
        "Tuần này ăn trưa khoảng 35k một bữa, không cay, đừng lặp món, gần cổng B",
        "meal_plan",
        {
            "budget_per_meal_vnd": 35000,
            "must.not_spicy": True,
            "variety": "no_repeat_plan",
            "prefer.near": True,
        },
    ),
    (
        "tuan nay an trua khoang 35k mot bua, khong cay, dung lap mon, gan cong B",
        "meal_plan",
        {
            "budget_per_meal_vnd": 35000,
            "must.not_spicy": True,
            "variety": "no_repeat_plan",
            "prefer.near": True,
        },
    ),
    (
        "tối nay 2 người, 80k, không cay",
        "golden_hour",
        {"people": 2, "budget_total_vnd": 80000, "must.not_spicy": True},
    ),
    ("80k cho 2 người", "golden_hour", {"people": 2, "budget_total_vnd": 80000, "budget_per_meal_vnd": None}),
    # money formats
    ("35 nghìn một bữa", "meal_plan", {"budget_per_meal_vnd": 35000}),
    ("35 ngàn 1 bữa", "meal_plan", {"budget_per_meal_vnd": 35000}),
    ("ba mươi lăm nghìn một bữa", "meal_plan", {"budget_per_meal_vnd": 35000}),
    ("50.000đ/suất", "meal_plan", {"budget_per_meal_vnd": 50000}),
    ("mỗi bữa tầm 40 thôi", "meal_plan", {"budget_per_meal_vnd": 40000}),
    ("khoảng 30-40k", "meal_plan", {"budget_per_meal_vnd": 40000}),
    ("năm chục một bữa", "meal_plan", {"budget_per_meal_vnd": 50000}),
    ("1tr2 cho cả nhóm 10 người", "golden_hour", {"budget_total_vnd": 1_200_000, "people": 10}),
    ("mình tôi thôi, tầm 50 cành", "golden_hour", {"people": 1, "budget_total_vnd": 50000}),
    ("35000", "same_day", {"budget_per_meal_vnd": 35000}),
    # people / slang
    ("hai đứa, 100 nghìn", "golden_hour", {"people": 2, "budget_total_vnd": 100000}),
    ("2 ng 70k", "golden_hour", {"people": 2, "budget_total_vnd": 70000}),
    ("vợ chồng mình, 90k", "golden_hour", {"people": 2}),
    ("một mình, 40k", "golden_hour", {"people": 1}),
    # constraints
    ("ko cay nha, 40k", "same_day", {"must.not_spicy": True}),
    ("k an dc cay", "same_day", {"must.not_spicy": True}),
    ("ăn chay, 40 nghìn/bữa", "same_day", {"must.vegetarian": True, "budget_per_meal_vnd": 40000}),
    ("chạy bộ xong muốn ăn bún bò 45k", "same_day", {"must.vegetarian": None, "prefer.keywords": ["bún bò"]}),
    ("dị ứng đậu phộng", "same_day", {"must.exclude_allergens": ["dau_phong"]}),
    ("di ung hai san va sua", "same_day", {"must.exclude_allergens": ["hai_san", "sua"]}),
    ("bị dị ứng tôm, cua", "same_day", {"must.exclude_allergens": ["hai_san"]}),
    ("không ăn được trứng", "same_day", {"must.exclude_allergens": ["trung"]}),
    ("dị ứng đậu nành với gluten", "same_day", {"must.exclude_allergens": ["dau_nanh", "gluten"]}),
    ("không ăn hành, tỏi", "same_day", {"avoid_keywords": ["hành", "tỏi"]}),
    ("bỏ hành, không ăn tỏi và ớt", "same_day", {"avoid_keywords": ["hành", "tỏi", "ớt"]}),
    ("không trứng, 35k", "meal_plan", {"avoid_keywords": ["trứng"], "variety": None}),
    ("cơm bò xào 40k", "same_day", {"avoid_keywords": [], "prefer.keywords": ["cơm", "bò", "xào"]}),
    # variety
    ("không lặp món, 35k", "meal_plan", {"variety": "no_repeat_plan"}),
    ("ko trung mon, 35k", "meal_plan", {"variety": "no_repeat_plan"}),
    ("mỗi ngày một món khác, 35k", "meal_plan", {"variety": "no_repeat_plan"}),
    # days
    ("thứ 2 đến thứ 4, 35k", "meal_plan", {"days": ["mon", "tue", "wed"]}),
    (
        "t2, t4, t6 cơm tấm 35.000đ",
        "meal_plan",
        {"days": ["mon", "wed", "fri"], "prefer.keywords": ["cơm tấm"]},
    ),
    ("thu hai va thu sau, 35k", "meal_plan", {"days": ["mon", "fri"]}),
    ("trừ thứ 4, 35k", "meal_plan", {"days": ["mon", "tue", "thu", "fri"]}),
    ("thử 2 món mới, 35k", "meal_plan", {"days": None}),
    # near
    ("gần đây thôi", "same_day", {"prefer.near": True}),
    ("đi bộ được, 40k", "same_day", {"prefer.near": True}),
    ("gan truong, 40k", "same_day", {"prefer.near": True}),
    ("gan heo xao 40k", "same_day", {"prefer.near": False}),
    # preferences
    ("thích cơm gà, 40k", "same_day", {"prefer.keywords": ["cơm gà"]}),
    ("cơm tấm hoặc bún bò 40k", "same_day", {"prefer.keywords": ["cơm tấm", "bún bò"]}),
    ("đồ uống gì mát mát 20k", "same_day", {"prefer.categories": ["do_uong"]}),
]


@pytest.mark.parametrize(("text", "screen", "expected"), H1_CASES, ids=[c[0][:40] for c in H1_CASES])
def test_h1_rule_cases(text: str, screen: Screen, expected: dict[str, Any]) -> None:
    intent = h1(text, screen)
    for field, value in expected.items():
        assert _get(intent, field) == value, field


def test_h1_80k_for_2_people_is_total_budget_even_on_meal_plan() -> None:
    intent = h1("80k cho 2 người", "meal_plan")
    assert intent.budget_total_vnd == 80000 and intent.budget_per_meal_vnd is None
    assert intent.missing_fields == ["budget_per_meal_vnd"] and intent.needs_clarification


# ----------------------------------------------------------------------------- out of range (§7.2)
@pytest.mark.parametrize(
    ("text", "screen", "field"),
    [
        ("0 người, 50k", "golden_hour", "people"),
        ("15 người 500k", "golden_hour", "people"),
        ("6 triệu một bữa", "meal_plan", "budget_per_meal_vnd"),
        ("0k một bữa", "meal_plan", "budget_per_meal_vnd"),
        ("thứ 7 với chủ nhật, 35k", "meal_plan", "days"),
        ("dị ứng hành", "same_day", "must.exclude_allergens"),
    ],
)
def test_out_of_range_becomes_null_missing_and_clarification(text: str, screen: Screen, field: str) -> None:
    intent = h1(text, screen)
    assert field in intent.missing_fields
    assert intent.needs_clarification and intent.clarification_question
    if field != "must.exclude_allergens":
        assert _get(intent, field) is None


def test_unknown_allergen_is_also_avoided() -> None:
    intent = h1("dị ứng hành", "same_day")
    assert intent.avoid_keywords == ["hành"] and intent.must.exclude_allergens == []


def test_people_question_names_the_range() -> None:
    assert "1 đến 10" in (h1("0 người, 50k", "golden_hour").clarification_question or "")


# ----------------------------------------------------------------------------- not understood
@pytest.mark.parametrize("text", ["I want cheap food please", "asdfgh qwerty zxcv", "", "😀😀😀"])
@pytest.mark.parametrize("screen", ["meal_plan", "same_day", "golden_hour"])
def test_nonsense_or_english_needs_clarification_with_example(text: str, screen: Screen) -> None:
    intent = h1(text, screen)
    assert intent.needs_clarification
    assert intent.clarification_question is not None and "ví dụ" in intent.clarification_question


def test_looks_vietnamese() -> None:
    assert rules.looks_vietnamese("cho mình 1 phần cơm")
    assert rules.looks_vietnamese("cho minh 1 phan com")
    assert not rules.looks_vietnamese("I want cheap food")


# ----------------------------------------------------------------------------- per-screen rules
def test_meal_plan_requires_budget_per_meal() -> None:
    intent = h1("không cay, gần trường", "meal_plan")
    assert intent.missing_fields == ["budget_per_meal_vnd"]
    assert "mỗi bữa" in (intent.clarification_question or "")


def test_same_day_without_budget_is_ok_with_note() -> None:
    intent, meta = parse_buyer_intent("cơm gà không cay", "same_day", settings=OFF)
    assert not intent.needs_clarification and intent.missing_fields == []
    assert "no_budget_filter" in meta.notes


def test_golden_hour_people_defaults_to_1_and_no_budget_limit_is_noted() -> None:
    intent, meta = parse_buyer_intent("món gì không cay", "golden_hour", settings=OFF)
    assert intent.people == 1 and not intent.needs_clarification
    assert {"people_defaulted_1", "no_budget_limit"} <= set(meta.notes)


def test_golden_hour_per_person_budget_gives_total() -> None:
    intent, meta = parse_buyer_intent("35k 1 người, 2 người", "golden_hour", settings=OFF)
    assert intent.people == 2 and intent.budget_per_meal_vnd == 35000 and intent.budget_total_vnd == 70000
    assert "budget_total_from_per_meal" in meta.notes


# ----------------------------------------------------------------------------- schema validators
def test_schema_enums_match_domain() -> None:
    assert set(ALLERGEN_IDS) == ALLERGENS
    assert set(CATEGORY_IDS) == {c.value for c in Category}


def test_validator_out_of_range_people_and_money() -> None:
    intent = BuyerIntent.model_validate(
        {"people": 11, "budget_total_vnd": 5_000_001, "budget_per_meal_vnd": 0}
    )
    assert intent.people is None and intent.budget_total_vnd is None and intent.budget_per_meal_vnd is None
    assert set(intent.missing_fields) == {"people", "budget_total_vnd", "budget_per_meal_vnd"}
    assert intent.needs_clarification


def test_validator_keeps_boundaries() -> None:
    intent = BuyerIntent.model_validate(
        {"people": 10, "budget_total_vnd": 5_000_000, "budget_per_meal_vnd": 1}
    )
    assert (intent.people, intent.budget_total_vnd, intent.budget_per_meal_vnd) == (10, 5_000_000, 1)
    assert intent.missing_fields == []


def test_validator_maps_allergen_names_and_flags_unknown() -> None:
    intent = BuyerIntent.model_validate({"must": {"exclude_allergens": ["đậu phộng", "hai_san", "hành"]}})
    assert intent.must.exclude_allergens == ["dau_phong", "hai_san"]
    assert intent.missing_fields == ["must.exclude_allergens"]


def test_validator_weekend_days_become_null() -> None:
    intent = BuyerIntent.model_validate({"days": ["mon", "sat"]})
    assert intent.days is None and intent.missing_fields == ["days"]


def test_validator_wrong_type_is_a_schema_error() -> None:
    with pytest.raises(ValidationError):
        BuyerIntent.model_validate({"people": "two"})
    with pytest.raises(ValidationError):
        BuyerIntent.model_validate({"must": {"not_spicy": "maybe"}})


# ----------------------------------------------------------------------------- H2 extraction
H2_CASES: list[tuple[str, list[tuple[str, float, str | None]], list[str]]] = [
    (
        "còn 2 ký sườn, 5 ký gạo, trứng còn 30 quả",
        [("sườn", 2, "ký"), ("gạo", 5, "ký"), ("trứng", 30, "quả")],
        [],
    ),
    (
        "con 2 ky suon, 5 ky gao, trung con 30 qua",
        [("suon", 2, "ky"), ("gao", 5, "ky"), ("trung", 30, "qua")],
        [],
    ),
    ("cơm sườn còn 14, bì chả còn 6", [("cơm sườn", 14, None), ("bì chả", 6, None)], []),
    ("sữa còn 1,5 lít và 2 hộp sữa đặc", [("sữa", 1.5, "lít"), ("sữa đặc", 2, "hộp")], []),
    ("thịt ba chỉ 2 ký rưỡi, hành 5 lạng", [("thịt ba chỉ", 2.5, "ký"), ("hành", 5, "lạng")], []),
    ("hết trứng rồi, gạo nửa ký", [("trứng", 0, None), ("gạo", 0.5, "ký")], []),
    ("trong kho còn 1 ký 2 đường", [("đường", 1.2, "ký")], []),
    ("còn 2 ký sườn 5 ký gạo", [("sườn", 2, "ký"), ("gạo", 5, "ký")], []),
    ("sườn: 2kg; gạo = 500g", [("sườn", 2, "kg"), ("gạo", 500, "g")], []),
    ("rau muống 3 bó, chả còn sáu", [("rau muống", 3, "bó"), ("chả", 6, None)], []),
    ("cá kho còn 5", [("cá kho", 5, None)], []),
    ("hôm nay mưa quá", [], ["hôm nay mưa quá"]),
    ("còn 5 ký", [], ["5 ký"]),
]


@pytest.mark.parametrize(("text", "items", "unmatched"), H2_CASES, ids=[c[0][:40] for c in H2_CASES])
def test_h2_rule_extraction(
    text: str, items: list[tuple[str, float, str | None]], unmatched: list[str]
) -> None:
    ex = rules.parse_merchant_utterance(text, "ingredient_stock")
    assert [(i.raw_name, i.quantity, i.unit_raw) for i in ex.items] == [(n, float(q), u) for n, q, u in items]
    assert ex.unmatched == unmatched


def test_h2_negative_quantity_is_kept_for_rejection() -> None:
    ex = rules.parse_merchant_utterance("gạo âm 5 ký", "ingredient_stock")
    assert ex.items[0].quantity == -5.0


# ----------------------------------------------------------------------------- H2 unit conversion
@pytest.mark.parametrize(
    ("qty", "unit", "base", "context", "expected"),
    [
        (2, "ký", "g", "ingredient_stock", (2000, None)),
        (2, "kg", "g", "ingredient_stock", (2000, None)),
        (0.3, "ký", "g", "ingredient_stock", (300, None)),
        (5, "lạng", "g", "ingredient_stock", (500, None)),
        (500, "g", "g", "ingredient_stock", (500, None)),
        (1.5, "lít", "ml", "ingredient_stock", (1500, None)),
        (30, "quả", "cai", "ingredient_stock", (30, None)),
        (2, "chục", "cai", "ingredient_stock", (20, None)),
        (7, None, "cai", "ingredient_stock", (7, None)),
        (2, "hộp", "ml", "ingredient_stock", (None, "unit_needs_size")),  # "mỗi hộp bao nhiêu ml?"
        (3, "quả", "g", "ingredient_stock", (None, "unit_needs_size")),
        (2, "vỉ", "cai", "ingredient_stock", (None, "unit_needs_size")),
        (2, "ký", "ml", "ingredient_stock", (None, "unit_mismatch")),
        (1, "lít", "g", "ingredient_stock", (None, "unit_mismatch")),
        (5, None, "g", "ingredient_stock", (None, "unit_missing")),
        (1.5, "quả", "cai", "ingredient_stock", (None, "quantity_not_integer")),
        (-5, "ký", "g", "ingredient_stock", (None, "quantity_negative")),
        (None, "ký", "g", "ingredient_stock", (None, "quantity_missing")),
        (2, "xô", "g", "ingredient_stock", (None, "unit_unknown")),
        (14, None, "g", "afternoon_16h", (14, None)),
        (6, "suất", "g", "end_of_day", (6, None)),
        (2, "ký", "cai", "afternoon_16h", (None, "unit_mismatch")),
    ],
)
def test_h2_unit_conversion(
    qty: float | None, unit: str | None, base: str, context: Any, expected: tuple[int | None, str | None]
) -> None:
    assert convert_quantity(qty, unit, base, context) == expected


# ----------------------------------------------------------------------------- robustness
_FUZZ_TOKENS = (
    "còn ký lạng lít quả hộp hết nửa rưỡi thứ t2 t 2 7 0 -5 1,5 1.500 50.000 35k k 1tr2 nghìn chục trăm người "
    "đứa ng không ko cay chay dị ứng đậu phộng tôm , ; . / - và gần đi bộ cơm phở gà bò bỏ hành ớt lặp trùng "
    "trứng mỗi bữa suất cho tổng âm xị 😀 漢 ü"
).split()


def test_rule_parsers_never_raise_on_junk() -> None:
    from app.ai.nlu.engine import parse_merchant_utterance
    from app.ai.nlu.schemas import CatalogEntry

    catalog = [
        CatalogEntry("G01", "Sườn heo", ("sườn",), "g"),
        CatalogEntry("G03", "Trứng gà", ("trứng",), "cai"),
    ]
    rnd = random.Random(20261210)
    for _ in range(300):
        text = " ".join(rnd.choice(_FUZZ_TOKENS) for _ in range(rnd.randint(0, 14)))
        if rnd.random() < 0.3:
            text = text.replace(" ", "")
        for screen in ("meal_plan", "same_day", "golden_hour"):
            h1(text, screen)
        parse_merchant_utterance(text, "ingredient_stock", catalog, settings=OFF)
        parse_merchant_utterance(text, "end_of_day", catalog, settings=OFF)
