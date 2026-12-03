"""Thin Gemini client for H1/H2 structured output (SYSTEM_DESIGN.md §16.3).

* JSON mode with the H1/H2 response schema, temperature 0, no SDK-level retries.
* Hard deadline (``llm_timeout_s``, default 5 s) for the whole call *including* the single retry.
* Retry once only when the answer does not validate (wrong schema); errors and timeouts are not retried.
* Returns ``None`` on any failure so the caller falls back to the rule parser. Never raises.
* The API key is never logged (it is redacted from any exception text we log).
"""

from __future__ import annotations

import logging
import re
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout
from typing import Any, Protocol, TypeVar

from pydantic import BaseModel, ValidationError

log = logging.getLogger(__name__)

M = TypeVar("M", bound=BaseModel)

# (system_instruction, prompt, response_schema, timeout_s) -> response text (or None)
RawCall = Callable[[str, str, dict[str, Any], float], str | None]

MIN_ATTEMPT_S = 0.3  # do not start a retry with less time than this left
_EXECUTOR = ThreadPoolExecutor(max_workers=4, thread_name_prefix="gemini")


class StructuredLLM(Protocol):
    @property
    def model_version(self) -> str: ...

    def generate(
        self, *, system: str, prompt: str, response_schema: dict[str, Any], output_model: type[M]
    ) -> M | None: ...


class GeminiClient:
    """Implements :class:`StructuredLLM`. ``raw_call`` replaces the network call in tests."""

    def __init__(
        self,
        *,
        api_key: str = "",
        model: str,
        timeout_s: float = 5.0,
        raw_call: RawCall | None = None,
        max_attempts: int = 2,
    ) -> None:
        if raw_call is None and not api_key:
            raise ValueError("GeminiClient needs an API key or a raw_call")
        self._api_key = api_key
        self._model = model
        self._timeout_s = timeout_s
        self._raw_call: RawCall = raw_call or self._genai_call
        self._max_attempts = max_attempts
        self._client: Any = None

    @property
    def model_version(self) -> str:
        return self._model

    def generate(
        self, *, system: str, prompt: str, response_schema: dict[str, Any], output_model: type[M]
    ) -> M | None:
        deadline = time.monotonic() + self._timeout_s
        for attempt in range(1, self._max_attempts + 1):
            remaining = deadline - time.monotonic()
            if remaining < (MIN_ATTEMPT_S if attempt > 1 else 0.001):
                log.warning("LLM %s: no time left for attempt %d", self._model, attempt)
                return None
            future = _EXECUTOR.submit(self._raw_call, system, prompt, response_schema, remaining)
            try:
                text = future.result(timeout=remaining)
            except FutureTimeout:
                future.cancel()
                log.warning("LLM %s: timeout after %.1fs", self._model, self._timeout_s)
                return None
            except Exception as exc:  # network, quota (429), SDK errors → fallback, never raise
                log.warning("LLM %s: call failed: %s", self._model, self._redact(exc))
                return None
            if not text:
                log.warning("LLM %s: empty response", self._model)
                return None
            try:
                return output_model.model_validate_json(_strip_fences(text))
            except (ValidationError, ValueError) as exc:
                log.warning(
                    "LLM %s: invalid schema (attempt %d): %s", self._model, attempt, type(exc).__name__
                )
        return None

    # ------------------------------------------------------------------ network
    def _genai_call(self, system: str, prompt: str, schema: dict[str, Any], timeout_s: float) -> str | None:
        from google import genai
        from google.genai import types

        if self._client is None:
            self._client = genai.Client(
                api_key=self._api_key,
                http_options=types.HttpOptions(retry_options=types.HttpRetryOptions(attempts=1)),
            )
        config = types.GenerateContentConfig(
            system_instruction=system,
            temperature=0.0,
            candidate_count=1,
            max_output_tokens=1024,
            response_mime_type="application/json",
            response_schema=schema,
            http_options=types.HttpOptions(
                timeout=max(1, int(timeout_s * 1000)), retry_options=types.HttpRetryOptions(attempts=1)
            ),
        )
        if "2.5-flash" in self._model and "lite" not in self._model:
            config.thinking_config = types.ThinkingConfig(thinking_budget=0)  # latency: 5 s budget
        response = self._client.models.generate_content(model=self._model, contents=prompt, config=config)
        text = response.text
        return text if isinstance(text, str) else None

    def _redact(self, exc: BaseException) -> str:
        msg = f"{type(exc).__name__}: {exc}"
        if self._api_key:
            msg = msg.replace(self._api_key, "***")
        return re.sub(r"key=[^&\s]+", "key=***", msg)[:300]


def _strip_fences(text: str) -> str:
    s = text.strip()
    if s.startswith("```"):
        s = re.sub(r"^```(?:json)?\s*", "", s)
        s = re.sub(r"\s*```$", "", s)
    return s


# ----------------------------------------------------------------------------- response schemas
def _nullable(kind: str, **extra: Any) -> dict[str, Any]:
    return {"type": kind, "nullable": True, **extra}


H1_RESPONSE_SCHEMA: dict[str, Any] = {
    "type": "OBJECT",
    "properties": {
        "people": _nullable("INTEGER"),
        "budget_total_vnd": _nullable("INTEGER"),
        "budget_per_meal_vnd": _nullable("INTEGER"),
        "days": _nullable(
            "ARRAY", items={"type": "STRING", "enum": ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]}
        ),
        "must": {
            "type": "OBJECT",
            "properties": {
                "not_spicy": _nullable("BOOLEAN"),
                "vegetarian": _nullable("BOOLEAN"),
                "exclude_allergens": {
                    "type": "ARRAY",
                    "items": {
                        "type": "STRING",
                        "enum": ["dau_phong", "hai_san", "sua", "trung", "gluten", "dau_nanh"],
                    },
                },
            },
            "required": ["not_spicy", "vegetarian", "exclude_allergens"],
        },
        "prefer": {
            "type": "OBJECT",
            "properties": {
                "keywords": {"type": "ARRAY", "items": {"type": "STRING"}},
                "categories": {
                    "type": "ARRAY",
                    "items": {"type": "STRING", "enum": ["com", "bun_pho", "banh_mi", "xoi", "do_uong"]},
                },
                "near": {"type": "BOOLEAN"},
            },
            "required": ["keywords", "categories", "near"],
        },
        "avoid_keywords": {"type": "ARRAY", "items": {"type": "STRING"}},
        "variety": _nullable("STRING", enum=["no_repeat_plan"]),
        "clarification_question": _nullable("STRING"),
    },
    "required": [
        "people",
        "budget_total_vnd",
        "budget_per_meal_vnd",
        "days",
        "must",
        "prefer",
        "avoid_keywords",
        "variety",
        "clarification_question",
    ],
    "property_ordering": [
        "people",
        "budget_total_vnd",
        "budget_per_meal_vnd",
        "days",
        "must",
        "prefer",
        "avoid_keywords",
        "variety",
        "clarification_question",
    ],
}

H2_RESPONSE_SCHEMA: dict[str, Any] = {
    "type": "OBJECT",
    "properties": {
        "items": {
            "type": "ARRAY",
            "items": {
                "type": "OBJECT",
                "properties": {
                    "raw_name": {"type": "STRING"},
                    "quantity": _nullable("NUMBER"),
                    "unit_raw": _nullable("STRING"),
                },
                "required": ["raw_name", "quantity", "unit_raw"],
                "property_ordering": ["raw_name", "quantity", "unit_raw"],
            },
        },
        "unmatched": {"type": "ARRAY", "items": {"type": "STRING"}},
    },
    "required": ["items", "unmatched"],
    "property_ordering": ["items", "unmatched"],
}
