"""Sessions (UC-C01) and the simulated clock (UC-C02, §9.1)."""

from __future__ import annotations

import secrets
from typing import Any, Literal

from fastapi import APIRouter, Request
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api import deps
from app.api.v1 import views
from app.db import models as m
from app.services import clock_service, session_service
from app.services.errors import DomainError

router = APIRouter()
NOTIFICATIONS_SHOWN = 30


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class CreateSessionIn(Strict):
    random_seed: bool = False


class P1Approval(Strict):
    choice: Literal["groupbuy", "standalone"]
    alpha: float = 0.75


class P4Approval(Strict):
    choice: Literal["accept_recommendation"]


class P6Approval(Strict):
    choice: Literal["accept_recommendation", "no_golden_hour"]
    safety_attested: bool = False


class Approvals(Strict):
    p1: P1Approval | None = None
    p4: P4Approval | None = None
    p6: P6Approval | None = None


class AdvanceIn(Strict):
    from_phase: Literal["P0", "P1", "P2", "P3", "P4", "P5", "P6", "P7", "P8"]
    from_step: Literal["P7a", "P7b", "P7c"] | None = None
    target: Literal["P1", "P2", "P3", "P4", "P5", "P6", "P7", "P7b", "P7c", "P8"]
    approvals: Approvals = Field(default_factory=Approvals)


def _cookie(resp: JSONResponse, sid: str) -> None:
    resp.set_cookie(
        deps.COOKIE,
        sid,
        httponly=True,
        samesite="lax",
        secure=deps.state().settings.cookie_secure,
        max_age=deps.state().settings.session_ttl_hours * 3600,
    )


@router.post("/sessions")
def create_session(request: Request, body: CreateSessionIn | None = None) -> JSONResponse:
    st = deps.state()
    key = request.headers.get("Idempotency-Key") or None
    seed = (
        secrets.randbelow(2**31 - 1) + 1
        if body is not None and body.random_seed
        else st.settings.default_seed
    )
    with deps.transaction() as db:
        session_service.purge_expired(db, st.settings.session_ttl_hours)
    with deps.transaction() as db:
        sess = session_service.create_session(db, st.ref, seed, key)
        sid = str(sess.session_id)
        out = {"session_id": sid, "seed": sess.seed, "epoch": sess.epoch}
    resp = JSONResponse(out, status_code=201)
    _cookie(resp, sid)
    return resp


@router.post("/sessions/reset")
def reset_session(request: Request) -> JSONResponse:
    def action(db: Session, sess: m.DemoSession) -> dict[str, Any]:
        session_service.reset_session(db, sess, deps.state().ref)
        return {"session_id": str(sess.session_id), "seed": sess.seed, "epoch": sess.epoch}

    return deps.write(request, "POST /sessions/reset", {}, action)


def clock_body(db: Session, sess: m.DemoSession) -> dict[str, Any]:
    st = deps.state()
    kind = clock_service.pending_kind(db, sess, st.ref)
    pending = None
    if kind is not None:
        pending = {"phase": sess.phase, "kind": kind, "payload": views.decision_payload(db, sess, kind)}
    notes = db.scalars(
        select(m.Notification)
        .where(m.Notification.session_id == sess.session_id)
        .order_by(m.Notification.seq.desc())
        .limit(NOTIFICATIONS_SHOWN)
    )
    return {
        "phase": sess.phase,
        "step": sess.step,
        "sim_now": sess.sim_now,
        "advancing": clock_service.is_advancing(sess),
        "version": sess.version,
        "epoch": sess.epoch,
        "seed": sess.seed,
        "pending_decision": pending,
        "notifications": [
            {"id": n.seq, "sim_at": n.sim_at, "text": n.text} for n in reversed(list(notes))
        ],  # oldest → newest
    }


@router.get("/clock")
def get_clock(request: Request) -> Any:
    return deps.read(request, clock_body)


@router.post("/clock/advance")
def advance(request: Request, body: AdvanceIn) -> JSONResponse:
    st = deps.state()
    sid = deps.session_id_of(request)
    if not request.headers.get("Idempotency-Key"):
        raise DomainError("IDEMPOTENCY_KEY_REQUIRED", "Thiếu header Idempotency-Key")
    deps.check_rate(sid)
    approvals = body.approvals.model_dump(exclude_none=True)
    if "p1" in approvals and approvals["p1"]["alpha"] not in (0.5, 0.75, 0.9):
        raise DomainError("VALIDATION_ERROR", "α phải là 0,5 / 0,75 / 0,9")
    try:
        result = clock_service.advance(
            deps.transaction,
            sid,
            st.ref,
            st.clock,
            from_phase=body.from_phase,
            from_step=body.from_step,
            target=body.target,
            approvals=approvals,
        )
    except DomainError:
        raise
    except Exception as exc:  # a clock job failed: steps before it are kept (§2.2 rule 4)
        with deps.transaction() as db:
            sess = deps.read_session(db, sid)
            reached = {"phase_reached": sess.phase, "step_reached": sess.step}
        raise DomainError(
            "JOB_FAILED", "Một việc tự động bị lỗi, giai đoạn đã chạy được giữ nguyên", reached
        ) from exc
    with deps.transaction() as db:
        sess = deps.read_session(db, sid)
        clock = clock_body(db, sess)
    out = {
        "status": result.status,
        "stopped_at": result.stopped_at,
        "phase": clock["phase"],
        "step": clock["step"],
        "sim_now": clock["sim_now"],
        "jobs_run": [j.as_dict() for j in result.jobs],
        "pending_decision": clock["pending_decision"],
        "notifications": clock["notifications"],
    }
    deps.touch(sid)
    return JSONResponse(jsonable_encoder(out))
