"""H1/H2 engine: LLM → validation → rule fallback, retry, timeout, cache, replay (§7.2, §7.3, §16.3).

The Gemini network call is replaced by a fake ``raw_call`` so the real retry/timeout logic of
:class:`GeminiClient` runs. One test drives the real google-genai SDK through an httpx mock transport.
"""

from __future__ import annotations

import json
import logging
import threading
import time
from collections.abc import Iterator, Sequence
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from app.ai.nlu import engine
from app.ai.nlu.engine import LLM_CACHE, parse_buyer_intent, parse_merchant_utterance
from app.ai.nlu.gemini import H1_RESPONSE_SCHEMA, GeminiClient
from app.ai.nlu.matching import match_name
from app.ai.nlu.schemas import BuyerIntent, CatalogEntry
from app.config import Settings

LIVE = Settings(llm_mode="live", gemini_api_key="", llm_timeout_s=0.5)
OFF = Settings(llm_mode="off", gemini_api_key="")


@pytest.fixture(autouse=True)
def _clear_cache() -> Iterator[None]:
    LLM_CACHE.clear()
    yield
    LLM_CACHE.clear()


def llm_json(**overrides: Any) -> str:
    base: dict[str, Any] = {
        "people": None,
        "budget_total_vnd": None,
        "budget_per_meal_vnd": None,
        "days": None,
        "must": {"not_spicy": None, "vegetarian": None, "exclude_allergens": []},
        "prefer": {"keywords": [], "categories": [], "near": False},
        "avoid_keywords": [],
        "variety": None,
        "clarification_question": None,
    }
    for k, v in overrides.items():
        if k in ("must", "prefer"):
            base[k] = {**base[k], **v}
        else:
            base[k] = v
    return json.dumps(base, ensure_ascii=False)


class FakeLLM:
    """Scripted raw_call: each call pops the next answer (str → returned, Exception → raised, float → sleep)."""

    def __init__(self, *answers: str | Exception | float) -> None:
        self.answers = list(answers)
        self.calls: list[tuple[str, str]] = []
        self.lock = threading.Lock()

    def __call__(self, system: str, prompt: str, schema: dict[str, Any], timeout_s: float) -> str | None:
        with self.lock:
            self.calls.append((system, prompt))
            answer = self.answers.pop(0) if self.answers else "{}"
        if isinstance(answer, Exception):
            raise answer
        if isinstance(answer, float):
            time.sleep(answer)
            return llm_json()
        return answer

    def client(self, timeout_s: float = 0.5) -> GeminiClient:
        return GeminiClient(model="gemini-test", timeout_s=timeout_s, raw_call=self)


# ============================================================================ H1 via LLM
def test_h1_valid_llm_answer_is_used() -> None:
    fake = FakeLLM(llm_json(people=2, budget_total_vnd=80000, must={"not_spicy": True}))
    intent, meta = parse_buyer_intent(
        "tối nay 2 người, 80k, không cay", "golden_hour", client=fake.client(), settings=LIVE
    )
    assert (intent.people, intent.budget_total_vnd, intent.must.not_spicy) == (2, 80000, True)
    assert meta.module == "H1" and meta.status == "ok" and not meta.fallback_used
    assert meta.model_version == "gemini-test" and "llm_called" in meta.notes
    assert len(fake.calls) == 1 and "golden_hour" in fake.calls[0][1]


def test_h1_invalid_schema_then_valid_retries_once() -> None:
    fake = FakeLLM('{"people": "two"', llm_json(budget_per_meal_vnd=35000))
    intent, meta = parse_buyer_intent("35k một bữa", "meal_plan", client=fake.client(), settings=LIVE)
    assert len(fake.calls) == 2
    assert intent.budget_per_meal_vnd == 35000 and not meta.fallback_used


def test_h1_invalid_twice_falls_back_to_rules() -> None:
    fake = FakeLLM("not json", '{"people": "two"}', llm_json())
    intent, meta = parse_buyer_intent(
        "35k một bữa, không cay", "meal_plan", client=fake.client(), settings=LIVE
    )
    assert len(fake.calls) == 2  # retried exactly once
    assert meta.fallback_used and meta.status == "fallback" and meta.model_version == "rules-v1"
    assert "llm_failed" in meta.notes
    assert intent.budget_per_meal_vnd == 35000 and intent.must.not_spicy is True


def test_h1_timeout_falls_back_without_retry() -> None:
    fake = FakeLLM(2.0)
    t0 = time.perf_counter()
    intent, meta = parse_buyer_intent(
        "35k một bữa", "meal_plan", client=fake.client(timeout_s=0.2), settings=LIVE
    )
    assert time.perf_counter() - t0 < 1.5  # never blocks the main flow
    assert meta.fallback_used and intent.budget_per_meal_vnd == 35000
    assert len(fake.calls) == 1


def test_h1_llm_error_falls_back_without_retry() -> None:
    fake = FakeLLM(RuntimeError("429 RESOURCE_EXHAUSTED"), llm_json())
    _intent, meta = parse_buyer_intent("35k một bữa", "meal_plan", client=fake.client(), settings=LIVE)
    assert meta.fallback_used and len(fake.calls) == 1


def test_h1_api_key_is_never_logged(caplog: pytest.LogCaptureFixture) -> None:
    secret = "AIzaSy-SECRET-123"

    def raw_call(system: str, prompt: str, schema: dict[str, Any], timeout_s: float) -> str:
        raise RuntimeError(f"403 for https://x/y?key={secret} with key {secret}")

    client = GeminiClient(api_key=secret, model="gemini-test", timeout_s=0.5, raw_call=raw_call)
    with caplog.at_level(logging.DEBUG):
        _intent, meta = parse_buyer_intent("35k", "meal_plan", client=client, settings=LIVE)
    assert meta.fallback_used
    assert caplog.records and secret not in caplog.text


def test_h1_validation_applies_to_llm_output_out_of_range() -> None:
    fake = FakeLLM(llm_json(people=15, budget_total_vnd=500000))
    intent, meta = parse_buyer_intent("15 người 500k", "golden_hour", client=fake.client(), settings=LIVE)
    assert not meta.fallback_used
    assert intent.people is None and "people" in intent.missing_fields
    assert intent.needs_clarification and "1 đến 10" in (intent.clarification_question or "")


def test_h1_llm_invented_preferences_are_dropped() -> None:
    fake = FakeLLM(llm_json(budget_per_meal_vnd=35000, prefer={"keywords": ["cơm", "phở"]}))
    intent, _ = parse_buyer_intent("cơm 35k một bữa", "meal_plan", client=fake.client(), settings=LIVE)
    assert intent.prefer.keywords == ["cơm"]


def test_h1_llm_not_understood_gets_template_question() -> None:
    fake = FakeLLM(llm_json(clarification_question="What do you mean?"))
    intent, meta = parse_buyer_intent("blah blah", "same_day", client=fake.client(), settings=LIVE)
    assert not meta.fallback_used and intent.needs_clarification
    assert intent.clarification_question and "ví dụ" in intent.clarification_question
    assert "not_understood" in meta.notes


def test_h1_llm_missing_required_field_asks_back() -> None:
    fake = FakeLLM(llm_json(must={"not_spicy": True}))
    intent, _ = parse_buyer_intent("không cay", "meal_plan", client=fake.client(), settings=LIVE)
    assert intent.missing_fields == ["budget_per_meal_vnd"] and intent.needs_clarification


# ----------------------------------------------------------------------------- cache / gate / modes
def test_h1_valid_llm_result_is_cached() -> None:
    fake = FakeLLM(llm_json(budget_per_meal_vnd=35000))
    parse_buyer_intent("35k một bữa", "meal_plan", client=fake.client(), settings=LIVE)
    intent, meta = parse_buyer_intent("  35K  một bữa ", "meal_plan", client=fake.client(), settings=LIVE)
    assert len(fake.calls) == 1 and "cache_hit" in meta.notes
    assert intent.budget_per_meal_vnd == 35000 and not meta.fallback_used
    # cache key includes the screen
    parse_buyer_intent("35k một bữa", "same_day", client=fake.client(), settings=LIVE)
    assert len(fake.calls) == 2


def test_h1_fallback_results_are_not_cached() -> None:
    failing = FakeLLM(RuntimeError("down"))
    parse_buyer_intent("35k một bữa", "meal_plan", client=failing.client(), settings=LIVE)
    working = FakeLLM(llm_json(budget_per_meal_vnd=35000))
    _intent, meta = parse_buyer_intent("35k một bữa", "meal_plan", client=working.client(), settings=LIVE)
    assert len(working.calls) == 1 and not meta.fallback_used


def test_h1_rate_limit_gate_forces_fallback_and_cache_skips_gate() -> None:
    fake = FakeLLM(llm_json(budget_per_meal_vnd=35000))
    gate_calls: list[int] = []

    def closed() -> bool:
        gate_calls.append(1)
        return False

    _i, meta = parse_buyer_intent(
        "35k một bữa", "meal_plan", client=fake.client(), llm_gate=closed, settings=LIVE
    )
    assert meta.fallback_used and "llm_rate_limited" in meta.notes and not fake.calls
    parse_buyer_intent("35k một bữa", "meal_plan", client=fake.client(), llm_gate=lambda: True, settings=LIVE)
    gate_calls.clear()
    _i, meta = parse_buyer_intent(
        "35k một bữa", "meal_plan", client=fake.client(), llm_gate=closed, settings=LIVE
    )
    assert "cache_hit" in meta.notes and not gate_calls and not meta.fallback_used


def test_h1_live_without_key_uses_rules() -> None:
    intent, meta = parse_buyer_intent("35k một bữa", "meal_plan", settings=LIVE)
    assert meta.fallback_used and "llm_unavailable" in meta.notes and intent.budget_per_meal_vnd == 35000


def test_h1_mode_off_never_calls_llm() -> None:
    fake = FakeLLM(llm_json())
    _i, meta = parse_buyer_intent("35k", "meal_plan", client=fake.client(), settings=OFF)
    assert meta.fallback_used and not fake.calls and "llm_off" in meta.notes


def test_h1_text_is_truncated_to_500_chars() -> None:
    _i, meta = parse_buyer_intent("cơm " * 200, "same_day", settings=OFF)
    assert "text_truncated" in meta.notes


def test_replay_mode_reads_fixtures(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    fixtures = {
        "H1": [
            {"screen": "golden_hour", "text": "Tối nay 2 người", "output": json.loads(llm_json(people=2))}
        ],
        "H2": [
            {
                "context": "ingredient_stock",
                "text": "sườn 2 ký",
                "output": {"items": [{"raw_name": "sườn", "quantity": 2, "unit_raw": "ký"}], "unmatched": []},
            }
        ],
    }
    path = tmp_path / "fixtures.json"
    path.write_text(json.dumps(fixtures, ensure_ascii=False), encoding="utf-8")
    monkeypatch.setenv(engine.REPLAY_ENV, str(path))
    replay = Settings(llm_mode="replay", gemini_api_key="")

    intent, meta = parse_buyer_intent("tối nay  2 người", "golden_hour", settings=replay)
    assert intent.people == 2 and not meta.fallback_used and meta.model_version == "replay:fixtures.json"
    _i, meta = parse_buyer_intent("không có trong fixture", "golden_hour", settings=replay)
    assert meta.fallback_used and "replay_miss" in meta.notes

    utt, meta = parse_merchant_utterance("sườn 2 ký", "ingredient_stock", CATALOG, settings=replay)
    assert not meta.fallback_used and utt.items[0].quantity_base == 2000


def test_real_sdk_request_shape_offline() -> None:
    """Drives google-genai through an httpx mock: JSON mode + schema sent, key only in a header."""
    httpx = pytest.importorskip("httpx")
    from google import genai
    from google.genai import types

    seen: dict[str, Any] = {}

    def handler(request: Any) -> Any:
        seen["url"] = str(request.url)
        seen["body"] = json.loads(request.content)
        seen["key"] = request.headers.get("x-goog-api-key")
        text = llm_json(people=2, budget_total_vnd=80000)
        return httpx.Response(
            200, json={"candidates": [{"content": {"role": "model", "parts": [{"text": text}]}}]}
        )

    client = GeminiClient(api_key="TEST-KEY", model="gemini-2.0-flash", timeout_s=2.0)
    client._client = genai.Client(
        api_key="TEST-KEY",
        http_options=types.HttpOptions(httpx_client=httpx.Client(transport=httpx.MockTransport(handler))),
    )
    out = client.generate(
        system="s", prompt="p", response_schema=H1_RESPONSE_SCHEMA, output_model=BuyerIntent
    )
    assert out is not None and out.people == 2
    gen = seen["body"]["generationConfig"]
    assert gen["responseMimeType"] == "application/json" and "responseSchema" in gen
    assert seen["key"] == "TEST-KEY" and "TEST-KEY" not in seen["url"]


# ============================================================================ H2
CATALOG: list[CatalogEntry] = [
    CatalogEntry("G01", "Sườn heo", ("sườn", "sườn non"), "g"),
    CatalogEntry("G02", "Gạo tẻ", ("gạo",), "g"),
    CatalogEntry("G03", "Trứng gà", ("trứng", "hột gà"), "cai"),
    CatalogEntry("G04", "Sữa tươi", ("sữa",), "ml"),
]
MENU: list[CatalogEntry] = [
    CatalogEntry("I0101", "Cơm tấm sườn nướng", ("cơm sườn",)),
    CatalogEntry("I0102", "Cơm tấm bì chả", ("bì chả", "cơm bì chả")),
]


class FakeEmbedder:
    """Fixed vectors for known texts; anything else is orthogonal to A and B."""

    def __init__(self, vectors: dict[str, Sequence[float]]) -> None:
        self.vectors = {k: np.asarray(v, dtype=np.float32) / np.linalg.norm(v) for k, v in vectors.items()}
        self.calls = 0

    @property
    def model_version(self) -> str:
        return "fake-e5"

    def _vec(self, text: str) -> np.ndarray:
        return self.vectors.get(text, np.array([0.0, 0.0, 1.0], dtype=np.float32))

    def embed_queries(self, texts: Sequence[str]) -> np.ndarray:
        self.calls += 1
        return np.stack([self._vec(t) for t in texts])

    def embed_passages(self, texts: Sequence[str]) -> np.ndarray:
        return self.embed_queries(texts)


A = (1.0, 0.0, 0.0)
B = (0.8, 0.6, 0.0)  # cos(A, B) = 0.8


def _query_with(cos_a: float, cos_b: float) -> tuple[float, float, float]:
    y = (cos_b - 0.8 * cos_a) / 0.6
    return (cos_a, y, float(np.sqrt(max(0.0, 1 - cos_a**2 - y**2))))


def _embedder(query: str, cos_a: float, cos_b: float) -> FakeEmbedder:
    vectors: dict[str, Sequence[float]] = {query: _query_with(cos_a, cos_b)}
    for s in ("Sườn heo", "sườn", "sườn non"):
        vectors[s] = A
    for s in ("Gạo tẻ", "gạo"):
        vectors[s] = B
    return FakeEmbedder(vectors)


def test_h2_spec_example_with_alias_matching_and_conversion() -> None:
    utt, meta = parse_merchant_utterance(
        "còn 2 ký sườn, 5 ký gạo, trứng còn 30 quả", "ingredient_stock", CATALOG, settings=OFF
    )
    got = [(i.matched_id, i.match_score, i.quantity_base, i.issue) for i in utt.items]
    assert got == [("G01", 1.0, 2000, None), ("G02", 1.0, 5000, None), ("G03", 1.0, 30, None)]
    assert utt.needs_confirmation is True and utt.unmatched == []
    assert meta.module == "H2" and meta.fallback_used and "e5_unavailable" in meta.notes


def test_h2_no_diacritics_matches_aliases() -> None:
    utt, _ = parse_merchant_utterance(
        "con 2 ky suon, trung con 30 qua", "ingredient_stock", CATALOG, settings=OFF
    )
    assert [(i.matched_id, i.quantity_base) for i in utt.items] == [("G01", 2000), ("G03", 30)]


def test_h2_count_word_for_ml_ingredient_asks_size() -> None:
    utt, _ = parse_merchant_utterance("2 hộp sữa", "ingredient_stock", CATALOG, settings=OFF)
    item = utt.items[0]
    assert item.matched_id == "G04" and item.quantity_base is None and item.issue == "unit_needs_size"
    assert item.question == "Mỗi hộp Sữa tươi bao nhiêu ml?"


def test_h2_negative_quantity_is_rejected() -> None:
    utt, _ = parse_merchant_utterance("gạo âm 5 ký", "ingredient_stock", CATALOG, settings=OFF)
    assert utt.items[0].quantity_base is None and utt.items[0].issue == "quantity_negative"


def test_h2_menu_context_counts_portions() -> None:
    utt, _ = parse_merchant_utterance("cơm sườn còn 14, bì chả còn 6", "afternoon_16h", MENU, settings=OFF)
    assert [(i.matched_id, i.quantity_base) for i in utt.items] == [("I0101", 14), ("I0102", 6)]


def test_h2_e5_match_accepted_above_threshold_and_margin() -> None:
    emb = _embedder("sườn cốt lết", 0.95, 0.80)
    m = match_name("sườn cốt lết", CATALOG[:2], emb)
    assert m.matched_id == "G01" and m.score == pytest.approx(0.95, abs=1e-5) and m.issue is None


def test_h2_e5_match_rejected_when_margin_too_small() -> None:
    emb = _embedder("thịt", 0.90, 0.89)
    m = match_name("thịt", CATALOG[:2], emb)
    assert m.matched_id is None and m.issue == "name_ambiguous" and m.suggestions[:2] == ("G01", "G02")


def test_h2_e5_match_rejected_below_threshold() -> None:
    emb = _embedder("nước mắm", 0.87, 0.5)
    m = match_name("nước mắm", CATALOG[:2], emb)
    assert m.matched_id is None and m.issue == "name_unmatched" and m.score == pytest.approx(0.87, abs=1e-5)


def test_h2_alias_shared_by_two_entries_is_ambiguous() -> None:
    catalog = [
        CatalogEntry("G01", "Sườn non", ("sườn",), "g"),
        CatalogEntry("G09", "Sườn cốt lết", ("sườn",), "g"),
    ]
    m = match_name("Sườn", catalog, None)
    assert m.matched_id is None and m.issue == "name_ambiguous" and set(m.suggestions) == {"G01", "G09"}


def test_h2_unmatched_name_has_question_and_unmatched_fragments_are_kept() -> None:
    emb = _embedder("nước mắm", 0.5, 0.4)
    utt, meta = parse_merchant_utterance(
        "nước mắm 2 chai, hôm nay mưa", "ingredient_stock", CATALOG, embedder=emb, settings=OFF
    )
    item = utt.items[0]
    assert item.matched_id is None and item.issue == "name_unmatched" and item.question
    assert item.suggestions and utt.unmatched == ["hôm nay mưa"]
    assert meta.model_version == "rules-v1+fake-e5"


def test_h2_llm_extraction_is_matched_and_converted() -> None:
    answer = json.dumps(
        {"items": [{"raw_name": "sườn", "quantity": 2.5, "unit_raw": "ký"}], "unmatched": []},
        ensure_ascii=False,
    )
    fake = FakeLLM(answer)
    utt, meta = parse_merchant_utterance(
        "sườn còn 2 ký rưỡi", "ingredient_stock", CATALOG, client=fake.client(), settings=LIVE
    )
    assert not meta.fallback_used and utt.items[0].quantity_base == 2500
    assert "Sườn heo" in fake.calls[0][1]  # catalogue names are sent, nothing personal


def test_h2_llm_invented_items_fall_back_to_rules() -> None:
    answer = json.dumps(
        {"items": [{"raw_name": "thịt bò", "quantity": 9, "unit_raw": "ký"}], "unmatched": []}
    )
    fake = FakeLLM(answer)
    utt, meta = parse_merchant_utterance(
        "còn 2 ký sườn", "ingredient_stock", CATALOG, client=fake.client(), settings=LIVE
    )
    assert meta.fallback_used and "llm_output_not_grounded" in meta.notes
    assert [(i.matched_id, i.quantity_base) for i in utt.items] == [("G01", 2000)]


def test_h2_llm_timeout_falls_back() -> None:
    fake = FakeLLM(2.0)
    utt, meta = parse_merchant_utterance(
        "còn 2 ký sườn", "ingredient_stock", CATALOG, client=fake.client(timeout_s=0.2), settings=LIVE
    )
    assert meta.fallback_used and utt.items[0].quantity_base == 2000
