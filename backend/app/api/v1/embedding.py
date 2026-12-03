"""Process-wide E5 embedder (loaded once, lazily). ``None`` when the model cannot be loaded:
retrieval and name matching then fall back to exact names / aliases (recorded in ai_runs)."""

from __future__ import annotations

import logging
import threading

from app.ai.retrieval import Embedder, TextEmbedder

log = logging.getLogger("smartmarket")
_LOCK = threading.Lock()
_EMBEDDER: TextEmbedder | None = None
_FAILED = False


def embedder() -> TextEmbedder | None:
    global _EMBEDDER, _FAILED
    if _EMBEDDER is not None or _FAILED:
        return _EMBEDDER
    with _LOCK:
        if _EMBEDDER is None and not _FAILED:
            from app.api import deps

            if deps._STATE is None:  # app not created yet (warm-up runs before ready=True)
                return None
            models = deps._STATE.settings.models_dir
            try:
                _EMBEDDER = Embedder(models / "e5-small-int8.onnx", models / "e5-tokenizer.json")
            except Exception:  # pragma: no cover - missing/corrupt model → documented fallback
                log.exception("E5 model unavailable; semantic matching disabled")
                _FAILED = True
    return _EMBEDDER
