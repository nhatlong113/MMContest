"""Buyer endpoints of the judge's buyer "Minh" (§9, UC-B01…B06).

AI endpoints (``/intent``, ``…/search``, ``/meal-plans/propose``) are not idempotent (§9.2) but are
rate-limited; H1 / E5 / solvers run before any write transaction. Writes go through ``deps.write``
(idempotency, session row lock, advancing check); reads through ``deps.read``.
"""

from __future__ import annotations

import uuid
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.api import deps
from app.api.v1.embedding import embedder
from app.db import models as m
from app.services import buyer_service as svc
from app.services.semantic import index_for

router = APIRouter(prefix="/buyer")

Id = Annotated[uuid.UUID, Field(strict=False)]
Text = Annotated[str, Field(min_length=1, max_length=500)]
Money = Annotated[int, Field(gt=0, le=5_000_000)]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class IntentIn(Strict):
    screen: Literal["meal_plan", "same_day", "golden_hour"]
    text: Text


class TextIntentIn(Strict):
    text: Text
    intent: dict[str, Any] | None = None  # edited intent, re-validated with the H1 schema


class ConfirmPlanIn(Strict):
    proposal_id: Id


class ModifyPreorderIn(Strict):
    item_id: str = Field(min_length=1, max_length=16)
    expected_unit_price_vnd: Money


class CreatePreorderIn(Strict):
    item_id: str = Field(min_length=1, max_length=16)
    expected_unit_price_vnd: Money


class ReservationLineIn(Strict):
    offer_id: Id
    qty: int = Field(ge=1, le=10)
    expected_unit_price_vnd: Money


class ReservationIn(Strict):
    lines: list[ReservationLineIn] = Field(min_length=1, max_length=10)


def _ai(sid: uuid.UUID) -> svc.AiContext:
    st = deps.state()
    return svc.AiContext(
        settings=st.settings, semantic=index_for(embedder(), st.ref), llm_gate=deps.llm_gate_for(sid)
    )


def _key(request: Request) -> str:
    return request.headers.get("Idempotency-Key", "").strip()


def _ai_call(request: Request, run: Any) -> Any:
    """Session → rate limit → AI work (no idempotency, §9.2)."""
    sid = deps.session_id_of(request)
    deps.check_rate(sid)
    out = run(sid)
    deps.touch(sid)
    return out


# ----------------------------------------------------------------------------- H1
@router.post("/intent")
def intent(request: Request, body: IntentIn) -> Any:
    return _ai_call(
        request,
        lambda sid: svc.parse_intent(deps.transaction, sid, _ai(sid), screen=body.screen, text=body.text),
    )


# ----------------------------------------------------------------------------- UC-B01 / B02
@router.post("/meal-plans/propose")
def propose(request: Request, body: TextIntentIn) -> Any:
    return _ai_call(
        request,
        lambda sid: svc.propose_meal_plan(
            deps.transaction, sid, deps.state().ref, _ai(sid), text=body.text, intent_override=body.intent
        ),
    )


@router.post("/meal-plans", status_code=201)
def confirm_plan(request: Request, body: ConfirmPlanIn) -> JSONResponse:
    def action(db: Session, sess: m.DemoSession) -> Any:
        return svc.confirm_meal_plan(
            db, sess, deps.state().ref, proposal_id=body.proposal_id, idempotency_key=_key(request)
        )

    return deps.write(request, "POST /buyer/meal-plans", body.model_dump(mode="json"), action, status=201)


@router.patch("/preorders/{preorder_id}")
def modify_preorder(request: Request, preorder_id: uuid.UUID, body: ModifyPreorderIn) -> JSONResponse:
    def action(db: Session, sess: m.DemoSession) -> Any:
        return svc.modify_preorder(
            db,
            sess,
            deps.state().ref,
            preorder_id,
            item_id=body.item_id,
            expected_unit_price_vnd=body.expected_unit_price_vnd,
            idempotency_key=_key(request),
        )

    return deps.write(request, f"PATCH /buyer/preorders/{preorder_id}", body.model_dump(mode="json"), action)


@router.delete("/preorders/{preorder_id}")
def cancel_preorder(request: Request, preorder_id: uuid.UUID) -> JSONResponse:
    return deps.write(
        request,
        f"DELETE /buyer/preorders/{preorder_id}",
        {},
        lambda db, sess: svc.cancel_preorder(db, sess, deps.state().ref, preorder_id),
    )


@router.get("/preorders/{preorder_id}/alternatives")
def alternatives(request: Request, preorder_id: uuid.UUID) -> Any:
    return deps.read(request, lambda db, sess: svc.alternatives(db, sess, deps.state().ref, preorder_id))


# ----------------------------------------------------------------------------- UC-B03
@router.post("/same-day/search")
def same_day_search(request: Request, body: TextIntentIn) -> Any:
    return _ai_call(
        request,
        lambda sid: svc.search_same_day(
            deps.transaction, sid, deps.state().ref, _ai(sid), text=body.text, intent_override=body.intent
        ),
    )


@router.post("/preorders", status_code=201)
def create_preorder(request: Request, body: CreatePreorderIn) -> JSONResponse:
    def action(db: Session, sess: m.DemoSession) -> Any:
        return svc.order_same_day(
            db,
            sess,
            deps.state().ref,
            item_id=body.item_id,
            expected_unit_price_vnd=body.expected_unit_price_vnd,
            idempotency_key=_key(request),
        )

    return deps.write(request, "POST /buyer/preorders", body.model_dump(mode="json"), action, status=201)


# ----------------------------------------------------------------------------- UC-B04 / B05
@router.post("/golden-hour/search")
def golden_hour_search(request: Request, body: TextIntentIn) -> Any:
    return _ai_call(
        request,
        lambda sid: svc.search_golden_hour(
            deps.transaction, sid, deps.state().ref, _ai(sid), text=body.text, intent_override=body.intent
        ),
    )


@router.post("/reservations", status_code=201)
def create_reservation(request: Request, body: ReservationIn) -> JSONResponse:
    def action(db: Session, sess: m.DemoSession) -> Any:
        return svc.reserve(
            db,
            sess,
            deps.state().ref,
            lines=[(ln.offer_id, ln.qty, ln.expected_unit_price_vnd) for ln in body.lines],
            idempotency_key=_key(request),
        )

    return deps.write(request, "POST /buyer/reservations", body.model_dump(mode="json"), action, status=201)


@router.post("/reservations/{group_id}/cancel")
def cancel_reservation(request: Request, group_id: uuid.UUID) -> JSONResponse:
    return deps.write(
        request,
        f"POST /buyer/reservations/{group_id}/cancel",
        {},
        lambda db, sess: svc.cancel_reservation(db, sess, deps.state().ref, group_id),
    )


# ----------------------------------------------------------------------------- UC-B06
@router.get("/orders")
def orders(request: Request) -> Any:
    return deps.read(request, lambda db, sess: svc.orders(db, sess, deps.state().ref))


@router.get("/impact")
def impact(request: Request) -> Any:
    return deps.read(request, lambda db, sess: svc.impact(db, sess, deps.state().ref))


@router.post("/orders/{order_id}/self-pickup")
def self_pickup(request: Request, order_id: uuid.UUID) -> JSONResponse:
    return deps.write(
        request,
        f"POST /buyer/orders/{order_id}/self-pickup",
        {},
        lambda db, sess: svc.self_pickup(db, sess, deps.state().ref, order_id),
    )
