"""Shared API plumbing (§9): session cookie, per-session serialized write transactions, phase
checks, idempotency records and per-session rate limiting."""

from __future__ import annotations

import hashlib
import json
import threading
import time
import uuid
from collections import defaultdict, deque
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any

from fastapi import Request
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse
from sqlalchemy import update
from sqlalchemy.orm import Session, sessionmaker

from app.config import Settings
from app.db import models as m
from app.db.engine import lock_session_row
from app.domain.enums import Phase
from app.services.clock_service import ClockConfig, is_advancing
from app.services.errors import DomainError
from app.services.refdata import RefData
from app.services.session_service import utcnow

COOKIE = "sm_session"
# Not replayed by idempotency: the same request may succeed a moment later.
TRANSIENT = {"PHASE_NOT_ALLOWED", "SESSION_NOT_FOUND", "RATE_LIMITED", "SERVICE_STARTING", "OVERLOADED"}


@dataclass
class AppState:
    settings: Settings
    factory: sessionmaker[Session]
    ref: RefData
    clock: ClockConfig
    ready: bool = False


_STATE: AppState | None = None


def set_state(state: AppState) -> None:
    global _STATE
    _STATE = state


def state() -> AppState:
    if _STATE is None or not _STATE.ready:
        raise DomainError("SERVICE_STARTING", "Hệ thống đang khởi động, vui lòng thử lại sau vài giây")
    return _STATE


@contextmanager
def transaction() -> Iterator[Session]:
    """One unit of work: commits on success, rolls back on any error."""
    db = state().factory()
    try:
        with db.begin():
            yield db
    finally:
        db.close()


def session_id_of(request: Request) -> uuid.UUID:
    raw = request.cookies.get(COOKIE)
    try:
        return uuid.UUID(raw or "")
    except ValueError as exc:
        raise DomainError("SESSION_NOT_FOUND", "Chưa có phiên dùng thử, hãy bấm Trải nghiệm ngay") from exc


def touch(sid: uuid.UUID) -> None:
    """``last_seen_at`` is updated by its own statement, outside business transactions (§9)."""
    with transaction() as db:
        db.execute(update(m.DemoSession).where(m.DemoSession.session_id == sid).values(last_seen_at=utcnow()))


def read_session(db: Session, sid: uuid.UUID) -> m.DemoSession:
    sess = db.get(m.DemoSession, sid)
    if sess is None:
        raise DomainError("SESSION_NOT_FOUND", "Phiên không tồn tại hoặc đã hết hạn")
    return sess


def require_phase(sess: m.DemoSession, *allowed: Phase) -> None:
    if Phase(sess.phase) not in allowed:
        raise DomainError(
            "PHASE_NOT_ALLOWED",
            "Thao tác không dùng được ở giai đoạn hiện tại",
            {"phase": sess.phase, "allowed": [p.value for p in allowed]},
        )


# ----------------------------------------------------------------------------- rate limiting
class RateLimiter:
    def __init__(self) -> None:
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def allow(self, key: str, limit: int, window_s: float = 60.0) -> bool:
        now = time.monotonic()
        with self._lock:
            q = self._hits[key]
            while q and now - q[0] > window_s:
                q.popleft()
            if len(q) >= limit:
                return False
            q.append(now)
            return True


WRITE_LIMIT = RateLimiter()
LLM_LIMIT = RateLimiter()


def check_rate(sid: uuid.UUID) -> None:
    if not WRITE_LIMIT.allow(str(sid), state().settings.requests_per_minute_per_session):
        raise DomainError("RATE_LIMITED", "Thao tác quá nhanh, vui lòng thử lại sau ít giây")


def llm_gate_for(sid: uuid.UUID) -> Callable[[], bool]:
    """LLM budget per session (6/min); over budget → rule-based fallback, never an error."""
    return lambda: LLM_LIMIT.allow(f"llm:{sid}", state().settings.llm_calls_per_minute_per_session)


# ----------------------------------------------------------------------------- write wrapper
def _hash(body: Any) -> str:
    return hashlib.sha256(
        json.dumps(jsonable_encoder(body), sort_keys=True, ensure_ascii=False).encode()
    ).hexdigest()


def write(
    request: Request,
    endpoint: str,
    body: Any,
    action: Callable[[Session, m.DemoSession], Any],
    *,
    status: int = 200,
) -> JSONResponse:
    """§9 order: session → Idempotency-Key → rate limit → (validation done by FastAPI) → lock the
    session row → advancing check → action (ownership, phase, state, rules) → store the response."""
    sid = session_id_of(request)
    key = request.headers.get("Idempotency-Key", "").strip()
    if not key or len(key) > 120:
        raise DomainError("IDEMPOTENCY_KEY_REQUIRED", "Thiếu header Idempotency-Key")
    digest = _hash({"endpoint": endpoint, "body": body})
    with transaction() as db:
        if db.get(m.DemoSession, sid) is None:
            raise DomainError("SESSION_NOT_FOUND", "Phiên không tồn tại hoặc đã hết hạn")
        rec = db.get(m.IdempotencyRecord, (sid, key))
        if rec is not None:
            if rec.request_hash != digest:
                raise DomainError("IDEMPOTENCY_CONFLICT", "Idempotency-Key đã dùng cho yêu cầu khác")
            return JSONResponse(rec.response_json, status_code=rec.http_status)
    check_rate(sid)
    try:
        with transaction() as db:
            sess = lock_session_row(db, sid)
            if sess is None:
                raise DomainError("SESSION_NOT_FOUND", "Phiên không tồn tại hoặc đã hết hạn")
            if is_advancing(sess):
                raise DomainError("PHASE_NOT_ALLOWED", "Phiên đang tua đồng hồ, vui lòng chờ")
            payload = jsonable_encoder(action(db, sess))
            sess.version += 1
            db.add(
                m.IdempotencyRecord(
                    session_id=sid,
                    key=key,
                    endpoint=endpoint,
                    request_hash=digest,
                    response_json=payload,
                    http_status=status,
                    created_at=utcnow(),
                )
            )
    except DomainError as err:
        if err.http_status < 500 and err.code not in TRANSIENT:  # business 4xx are replayed too (§9)
            payload = error_body(err)
            with transaction() as db:
                if db.get(m.IdempotencyRecord, (sid, key)) is None:
                    db.add(
                        m.IdempotencyRecord(
                            session_id=sid,
                            key=key,
                            endpoint=endpoint,
                            request_hash=digest,
                            response_json=payload,
                            http_status=err.http_status,
                            created_at=utcnow(),
                        )
                    )
        raise
    touch(sid)
    return JSONResponse(payload, status_code=status)


def error_body(err: DomainError) -> dict[str, Any]:
    details = dict(err.details)
    if isinstance(details.get("violations"), list):  # UI contract: [{code, message, ref}]
        details["violations"] = [
            v if isinstance(v, dict) else {"code": err.code, "message": str(v), "ref": None}
            for v in details["violations"]
        ]
    return {
        "status": err.http_status,
        "code": err.code,
        "message": err.message,
        "details": jsonable_encoder(details),
    }


def read(request: Request, action: Callable[[Session, m.DemoSession], Any]) -> Any:
    """Read-only request inside one transaction (no row lock, no idempotency, no rate limit)."""
    sid = session_id_of(request)
    with transaction() as db:
        sess = read_session(db, sid)
        return jsonable_encoder(action(db, sess))
