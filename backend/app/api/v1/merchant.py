"""Merchant endpoints of the judge's shop M01 (§9, UC-M01…M09)."""

from __future__ import annotations

import uuid
from typing import Any, Literal

from fastapi import APIRouter, Query, Request
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.nlu.engine import parse_merchant_utterance
from app.ai.nlu.schemas import CatalogEntry
from app.api import deps
from app.api.v1 import views
from app.db import models as m
from app.domain.core import validate_item_settings
from app.domain.enums import (
    ApprovedBy,
    CheckpointContext,
    CheckpointSource,
    DecidedBy,
    ParticipationChoice,
    Phase,
    PickedUpBy,
    PickupOwner,
)
from app.services import (
    cookplan_service,
    dayclose_service,
    ghrec_service,
    inventory,
    needs_service,
    preorder_service,
)
from app.services import goldenhour_service as gh
from app.services.errors import DomainError
from app.services.session_service import log_ai

router = APIRouter(prefix="/merchant")


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


# ----------------------------------------------------------------------------- natural language (H2)
class NlParseIn(Strict):
    context: Literal["ingredient_stock", "afternoon_16h", "end_of_day"]
    text: str = Field(min_length=1, max_length=1000)


NL_PHASES = {
    "ingredient_stock": (Phase.P0, Phase.P1, Phase.P3),
    "afternoon_16h": (Phase.P6,),
    "end_of_day": (Phase.P8,),
}


@router.post("/nl/parse")
def nl_parse(request: Request, body: NlParseIn) -> Any:
    st = deps.state()
    sid = deps.session_id_of(request)
    deps.check_rate(sid)
    with deps.transaction() as db:
        sess = deps.read_session(db, sid)
        deps.require_phase(sess, *NL_PHASES[body.context])
        mid = sess.judge_merchant_id
    ref = st.ref
    if body.context == "ingredient_stock":
        catalog = [
            CatalogEntry(i.ingredient_id, i.name, i.aliases, i.base_unit) for i in ref.ingredients.values()
        ]
    else:
        catalog = [
            CatalogEntry(iid, ref.items[iid].name, ref.items[iid].tags, "cai")
            for iid in sorted(ref.items_by_merchant[mid])
        ]
    from app.api.v1.embedding import embedder  # lazily loaded, shared with retrieval

    utter, meta = parse_merchant_utterance(
        body.text,
        body.context,
        catalog,
        embedder=embedder(),
        llm_gate=deps.llm_gate_for(sid),
        settings=st.settings,
    )
    with deps.transaction() as db:
        run_id = log_ai(
            db, sid, meta, {"context": body.context, "text": body.text}, utter.model_dump(mode="json")
        )
    out = utter.model_dump(mode="json")
    out.update(ai_run_id=str(run_id), fallback_used=meta.fallback_used)
    return out


# ----------------------------------------------------------------------------- ingredients (UC-M01)
class QtyLine(Strict):
    ingredient_id: str
    qty_base: int = Field(ge=0, le=10_000_000)


class AdjustIn(Strict):
    items: list[QtyLine] = Field(min_length=1, max_length=50)
    ai_run_id: uuid.UUID | None = None


@router.get("/ingredients")
def get_ingredients(request: Request) -> Any:
    return deps.read(request, views.ingredients_view)


@router.post("/ingredients/adjust")
def adjust_ingredients(request: Request, body: AdjustIn) -> JSONResponse:
    st = deps.state()

    def action(db: Session, sess: m.DemoSession) -> dict[str, Any]:
        ref = st.ref
        ids = [x.ingredient_id for x in body.items]
        unknown = sorted(set(ids) - set(ref.ingredients))
        if unknown:
            raise DomainError("NOT_FOUND", "Nguyên liệu không tồn tại", {"ingredients": unknown})
        if len(set(ids)) != len(ids):
            raise DomainError("VALIDATION_ERROR", "Mỗi nguyên liệu chỉ một dòng")
        if not views.can_adjust(db, sess):
            raise DomainError(
                "PHASE_NOT_ALLOWED", "Chỉ cập nhật tồn ở P0–P1 (P3: quán không có đơn nguyên liệu)"
            )
        mid, d = sess.judge_merchant_id, sess.service_date
        adjusted = []
        for line in body.items:
            ing = ref.ingredients[line.ingredient_id]
            before = inventory.inventory_on(db, sess.session_id, mid, d).get(ing.ingredient_id, 0)
            offers = [
                (o.tiers[0].price_per_pack_vnd, o.pack_size)
                for o in ref.offers
                if o.ingredient_id == ing.ingredient_id
            ]
            inventory.adjust_to(
                db,
                sess.session_id,
                merchant_id=mid,
                ingredient_id=ing.ingredient_id,
                target_qty=line.qty_base,
                on=d,
                shelf_life_days=ing.shelf_life_days,
                unit_price=inventory.cheapest_unit_price(offers),
                sim_at=sess.sim_now,
            )
            adjusted.append(
                {"ingredient_id": ing.ingredient_id, "qty_before": before, "qty_after": line.qty_base}
            )
        recomputed = False
        if Phase(sess.phase) == Phase.P1:  # BR-23: needs recomputed, choice cleared
            rows = needs_service.needs_rows(db, needs_service.ensure_cycle(db, sess, ref), mid)
            alpha = rows[0].service_level_alpha if rows else 0.75
            needs_service.compute_needs(db, sess, ref, mid, alpha=alpha, data_dir=st.settings.data_dir)
            recomputed = True
        return {"adjusted": adjusted, "needs_recomputed": recomputed}

    return deps.write(request, "POST /merchant/ingredients/adjust", body.model_dump(mode="json"), action)


# ----------------------------------------------------------------------------- settings (UC-M02)
class ItemSettingsPatch(Strict):
    list_price_vnd: int | None = Field(default=None, gt=0, le=10_000_000)
    preorder_price_vnd: int | None = Field(default=None, gt=0, le=10_000_000)
    floor_price_vnd: int | None = Field(default=None, gt=0, le=10_000_000)
    preorder_capacity: int | None = Field(default=None, ge=0, le=10_000)
    golden_hour_enabled: bool | None = None


class MerchantSettingsPatch(Strict):
    auto_standalone_if_unconfirmed: bool


@router.get("/items")
def get_items(request: Request) -> Any:
    return deps.read(request, views.items_view)


@router.get("/items/{item_id}/settings")
def get_item_settings(request: Request, item_id: str) -> Any:
    def action(db: Session, sess: m.DemoSession) -> Any:
        for it in views.items_view(db, sess)["items"]:
            if it["item_id"] == item_id:
                return it
        raise DomainError("NOT_FOUND", "Món không thuộc quán của bạn")

    return deps.read(request, action)


@router.patch("/items/{item_id}/settings")
def patch_item_settings(request: Request, item_id: str, body: ItemSettingsPatch) -> JSONResponse:
    st = deps.state()

    def action(db: Session, sess: m.DemoSession) -> Any:
        ref = st.ref
        if item_id not in ref.items or ref.items[item_id].merchant_id != sess.judge_merchant_id:
            raise DomainError("NOT_FOUND", "Món không thuộc quán của bạn")
        deps.require_phase(sess, Phase.P0)
        s = db.get(m.ItemSetting, (sess.session_id, item_id))
        assert s is not None
        new = {
            **{k: getattr(s, k) for k in ItemSettingsPatch.model_fields},
            **body.model_dump(exclude_none=True),
        }
        errors = validate_item_settings(
            new["list_price_vnd"], new["preorder_price_vnd"], new["floor_price_vnd"]
        )
        received = preorder_service.capacity_used(db, sess.session_id, item_id, sess.service_date)
        if new["preorder_capacity"] < received:
            errors.append(f"BR-07: sức chứa đặt trước ≥ {received} suất đã nhận")
        others = sum(
            x.preorder_capacity
            for x in db.scalars(select(m.ItemSetting).where(m.ItemSetting.session_id == sess.session_id))
            if x.item_id != item_id and ref.items[x.item_id].merchant_id == sess.judge_merchant_id
        )
        cap = ref.merchants[sess.judge_merchant_id].daily_cook_capacity
        if others + new["preorder_capacity"] > cap:
            errors.append(f"BR-07: tổng sức chứa đặt trước ≤ sức nấu {cap}")
        if errors:
            raise DomainError("INVALID_SETTINGS", "Cài đặt chưa hợp lệ", {"violations": errors})
        for k, v in new.items():
            setattr(s, k, v)
        db.flush()
        return next(it for it in views.items_view(db, sess)["items"] if it["item_id"] == item_id)

    return deps.write(
        request, f"PATCH /merchant/items/{item_id}/settings", body.model_dump(mode="json"), action
    )


@router.get("/settings")
def get_settings_(request: Request) -> Any:
    def action(db: Session, sess: m.DemoSession) -> Any:
        ms = db.get(m.MerchantSetting, (sess.session_id, sess.judge_merchant_id))
        assert ms is not None
        return {
            "merchant_id": ms.merchant_id,
            "auto_standalone_if_unconfirmed": ms.auto_standalone_if_unconfirmed,
        }

    return deps.read(request, action)


@router.patch("/settings")
def patch_settings(request: Request, body: MerchantSettingsPatch) -> JSONResponse:
    def action(db: Session, sess: m.DemoSession) -> Any:
        deps.require_phase(sess, Phase.P0)
        ms = db.get(m.MerchantSetting, (sess.session_id, sess.judge_merchant_id))
        assert ms is not None
        ms.auto_standalone_if_unconfirmed = body.auto_standalone_if_unconfirmed
        return {
            "merchant_id": ms.merchant_id,
            "auto_standalone_if_unconfirmed": ms.auto_standalone_if_unconfirmed,
        }

    return deps.write(request, "PATCH /merchant/settings", body.model_dump(mode="json"), action)


# ----------------------------------------------------------------------------- needs (UC-M03) and result (M04)
class NeedLineIn(Strict):
    ingredient_id: str
    need_confirmed: int = Field(ge=0, le=10_000_000)


class ConfirmNeedsIn(Strict):
    choice: Literal["groupbuy", "standalone"]
    alpha: float
    needs: list[NeedLineIn] | None = None


@router.get("/groupbuy/needs")
def get_needs(request: Request, alpha: float | None = Query(default=None)) -> Any:
    st = deps.state()
    sid = deps.session_id_of(request)
    db = st.factory()
    try:
        sess = deps.read_session(db, sid)
        deps.require_phase(sess, Phase.P1)
        view = views.needs_view(db, sess)
        if alpha is not None and view.get("status") is None and alpha != view["alpha"]:
            # read-only preview at another α: compute, render, roll back
            needs_service.compute_needs(
                db, sess, st.ref, sess.judge_merchant_id, alpha=alpha, data_dir=st.settings.data_dir
            )
            view = views.needs_view(db, sess)
        return jsonable_encoder(view)
    finally:
        db.rollback()
        db.close()


@router.post("/groupbuy/needs/confirm")
def confirm_needs(request: Request, body: ConfirmNeedsIn) -> JSONResponse:
    st = deps.state()

    def action(db: Session, sess: m.DemoSession) -> Any:
        deps.require_phase(sess, Phase.P1)
        if body.choice == "standalone" and body.needs:
            raise DomainError("VALIDATION_ERROR", "Mua riêng không gửi kèm danh sách nhu cầu")
        confirmed = {n.ingredient_id: n.need_confirmed for n in body.needs} if body.needs else None
        needs_service.confirm(
            db,
            sess,
            st.ref,
            choice=ParticipationChoice(body.choice),
            alpha=body.alpha,
            confirmed=confirmed,
            data_dir=st.settings.data_dir,
            now=sess.sim_now,
            decided_by=DecidedBy.MERCHANT,
        )
        return views.needs_view(db, sess)

    return deps.write(request, "POST /merchant/groupbuy/needs/confirm", body.model_dump(mode="json"), action)


@router.get("/groupbuy/result")
def groupbuy_result(request: Request) -> Any:
    def action(db: Session, sess: m.DemoSession) -> Any:
        deps.require_phase(sess, Phase.P2, Phase.P3, Phase.P4, Phase.P5, Phase.P6, Phase.P7, Phase.P8)
        return views.groupbuy_result_view(db, sess)

    return deps.read(request, action)


# ----------------------------------------------------------------------------- cook plan (UC-M05)
class CookLineIn(Strict):
    item_id: str
    lunch_qty: int = Field(ge=0, le=10_000)
    dinner_qty: int = Field(ge=0, le=10_000)


class ApproveIn(Strict):
    items: list[CookLineIn] = Field(min_length=1, max_length=50)


@router.get("/cook-plan")
def get_cook_plan(request: Request) -> Any:
    def action(db: Session, sess: m.DemoSession) -> Any:
        deps.require_phase(sess, Phase.P4, Phase.P5, Phase.P6, Phase.P7, Phase.P8)
        return views.cook_plan_view(db, sess)

    return deps.read(request, action)


@router.post("/cook-plan/approve")
def approve_cook_plan(request: Request, body: ApproveIn) -> JSONResponse:
    st = deps.state()

    def action(db: Session, sess: m.DemoSession) -> Any:
        plans = cookplan_service.plans_of(db, sess, sess.judge_merchant_id)
        ids = [x.item_id for x in body.items]
        if sorted(ids) != sorted(p.item_id for p in plans) or len(set(ids)) != len(ids):
            raise DomainError("VALIDATION_ERROR", "Phải gửi đủ mọi món của kế hoạch, mỗi món một dòng")
        deps.require_phase(sess, Phase.P4)
        cookplan_service.approve(
            db,
            sess,
            st.ref,
            sess.judge_merchant_id,
            {x.item_id: (x.lunch_qty, x.dinner_qty) for x in body.items},
            by=ApprovedBy.MERCHANT,
            now=sess.sim_now,
        )
        return views.cook_plan_view(db, sess)

    return deps.write(request, "POST /merchant/cook-plan/approve", body.model_dump(mode="json"), action)


# ----------------------------------------------------------------------------- pickups (UC-M06)
class PickupIn(Strict):
    pickup_code: str = Field(min_length=4, max_length=12)


def confirm_pickup(db: Session, sess: m.DemoSession, code: str, by: PickedUpBy) -> dict[str, Any]:
    ref = deps.state().ref
    pc = db.get(m.PickupCode, (sess.session_id, code.strip().upper()))
    if pc is None:
        raise DomainError("INVALID_PICKUP_CODE", "Mã lấy món không đúng")
    if pc.owner_type == PickupOwner.PREORDER.value:
        p = db.get(m.Preorder, pc.owner_id)
        if p is None or p.merchant_id != sess.judge_merchant_id:
            raise DomainError("INVALID_PICKUP_CODE", "Mã lấy món không thuộc quán này")
        deps.require_phase(sess, Phase.P5)
        preorder_service.pick_up_preorder(db, sess, p, sess.sim_now, by)
        return {
            "owner_type": "preorder",
            "order_id": str(p.preorder_id),
            "buyer_label": p.buyer_id,
            "lines": [{"item_name": ref.items[p.item_id].name, "qty": p.qty}],
            "total_vnd": p.qty * p.unit_price_vnd,
        }
    g = db.get(m.ReservationGroup, pc.owner_id)
    if g is None or g.merchant_id != sess.judge_merchant_id:
        raise DomainError("INVALID_PICKUP_CODE", "Mã lấy món không thuộc quán này")
    deps.require_phase(sess, Phase.P7)
    gh.pick_up_group(db, sess, g, sess.sim_now, by)
    lines = []
    for ln in db.scalars(select(m.ReservationLine).where(m.ReservationLine.group_id == g.group_id)):
        o = db.get(m.GoldenHourOffer, ln.offer_id)
        assert o is not None
        lines.append({"item_name": ref.items[o.item_id].name, "qty": ln.qty})
    return {
        "owner_type": "reservation_group",
        "order_id": str(g.group_id),
        "buyer_label": g.buyer_id,
        "lines": lines,
        "total_vnd": g.total_vnd,
    }


@router.post("/pickups/confirm")
def pickups_confirm(request: Request, body: PickupIn) -> JSONResponse:
    return deps.write(
        request,
        "POST /merchant/pickups/confirm",
        body.model_dump(mode="json"),
        lambda db, sess: confirm_pickup(db, sess, body.pickup_code, PickedUpBy.MERCHANT),
    )


# ----------------------------------------------------------------------------- stock checkpoints (UC-M07, M09)
class CountLine(Strict):
    item_id: str
    reported_on_hand: int = Field(ge=0, le=100_000)


class CheckpointIn(Strict):
    context: Literal["afternoon_16h", "end_of_day"]
    items: list[CountLine] = Field(min_length=1, max_length=50)
    source: Literal["merchant_nl", "merchant_form"]
    ai_run_id: uuid.UUID | None = None


@router.get("/stock-expected")
def stock_expected(request: Request, context: Literal["afternoon_16h", "end_of_day"] | None = None) -> Any:
    def action(db: Session, sess: m.DemoSession) -> Any:
        deps.require_phase(sess, Phase.P6, Phase.P8)
        ctx = context or ("afternoon_16h" if sess.phase == Phase.P6.value else "end_of_day")
        deps.require_phase(sess, Phase.P6 if ctx == "afternoon_16h" else Phase.P8)
        return views.stock_expected_view(db, sess, CheckpointContext(ctx))

    return deps.read(request, action)


@router.post("/stock-checkpoints")
def stock_checkpoints(request: Request, body: CheckpointIn) -> JSONResponse:
    st = deps.state()

    def action(db: Session, sess: m.DemoSession) -> Any:
        ref = st.ref
        mine = set(ref.items_by_merchant[sess.judge_merchant_id])
        ids = [x.item_id for x in body.items]
        if not set(ids) <= mine or len(set(ids)) != len(ids):
            raise DomainError("NOT_FOUND", "Món không thuộc quán của bạn hoặc bị lặp")
        counts = {x.item_id: x.reported_on_hand for x in body.items}
        source = CheckpointSource(body.source)
        if body.context == "afternoon_16h":
            deps.require_phase(sess, Phase.P6)
            expected = {
                i: dayclose_service.afternoon_expected(db, sess.session_id, i, sess.service_date) for i in ids
            }
            changed = dayclose_service.report_afternoon_counts(
                db, sess, ref, counts, source=source, now=sess.sim_now, ai_run_id=body.ai_run_id
            )
            for iid in changed:  # T4 re-run for items without an active offer (UC-M07)
                ghrec_service.recommend_item(db, sess, ref, iid)
        else:
            deps.require_phase(sess, Phase.P8)
            if set(ids) != mine:
                raise DomainError("VALIDATION_ERROR", "Đối soát cuối ngày phải gồm mọi món của quán")
            exp_rows = views.stock_expected_view(db, sess, CheckpointContext.END_OF_DAY)["items"]
            expected = {r["item_id"]: r["expected_on_hand"] for r in exp_rows}
            dayclose_service.reconcile(
                db,
                sess,
                ref,
                sess.judge_merchant_id,
                counts,
                source=source,
                now=sess.sim_now,
                ai_run_id=body.ai_run_id,
            )
        return {
            "context": body.context,
            "items": [
                {"item_id": i, "expected_on_hand": expected[i], "reported_on_hand": counts[i]} for i in ids
            ],
        }

    return deps.write(request, "POST /merchant/stock-checkpoints", body.model_dump(mode="json"), action)


# ----------------------------------------------------------------------------- golden hour (UC-M08)
class PublishIn(Strict):
    rec_id: uuid.UUID
    qty_total: int = Field(ge=1, le=10_000)
    price_vnd: int = Field(gt=0, le=10_000_000)
    safety_attested: bool


@router.get("/golden-hour/recommendations")
def gh_recommendations(request: Request) -> Any:
    def action(db: Session, sess: m.DemoSession) -> Any:
        deps.require_phase(sess, Phase.P6)
        return views.gh_recommendations_view(db, sess)

    return deps.read(request, action)


@router.post("/golden-hour/offers")
def gh_publish(request: Request, body: PublishIn) -> JSONResponse:
    st = deps.state()

    def action(db: Session, sess: m.DemoSession) -> Any:
        rec = db.get(m.GoldenHourRecommendation, body.rec_id)
        if (
            rec is None
            or rec.session_id != sess.session_id
            or st.ref.items[rec.item_id].merchant_id != sess.judge_merchant_id
        ):
            raise DomainError("NOT_FOUND", "Không tìm thấy đề xuất")
        deps.require_phase(sess, Phase.P6)
        offer = gh.publish(
            db,
            sess,
            st.ref,
            rec_id=body.rec_id,
            qty_total=body.qty_total,
            price_vnd=body.price_vnd,
            safety_attested=body.safety_attested,
            published_by=PickedUpBy.MERCHANT,
            now=sess.sim_now,
        )
        return views.offer_dict(db, offer)

    return deps.write(
        request, "POST /merchant/golden-hour/offers", body.model_dump(mode="json"), action, status=201
    )


@router.post("/golden-hour/recommendations/{rec_id}/decline")
def gh_decline(request: Request, rec_id: uuid.UUID) -> JSONResponse:
    st = deps.state()

    def action(db: Session, sess: m.DemoSession) -> Any:
        rec = db.get(m.GoldenHourRecommendation, rec_id)
        if (
            rec is None
            or rec.session_id != sess.session_id
            or st.ref.items[rec.item_id].merchant_id != sess.judge_merchant_id
        ):
            raise DomainError("NOT_FOUND", "Không tìm thấy đề xuất")
        deps.require_phase(sess, Phase.P6)
        gh.decline(db, sess, rec_id)
        return {"rec_id": str(rec_id), "decision": "declined"}

    return deps.write(request, f"POST /merchant/golden-hour/recommendations/{rec_id}/decline", {}, action)


@router.post("/golden-hour/offers/{offer_id}/cancel")
def gh_cancel(request: Request, offer_id: uuid.UUID) -> JSONResponse:
    st = deps.state()

    def action(db: Session, sess: m.DemoSession) -> Any:
        offer = db.get(m.GoldenHourOffer, offer_id)
        if (
            offer is None
            or offer.session_id != sess.session_id
            or offer.merchant_id != sess.judge_merchant_id
        ):
            raise DomainError("NOT_FOUND", "Không tìm thấy ưu đãi")
        deps.require_phase(sess, Phase.P6)
        gh.cancel_offer(db, sess, offer, sess.sim_now)
        ghrec_service.recommend_item(db, sess, st.ref, offer.item_id)
        return views.offer_dict(db, offer)

    return deps.write(request, f"POST /merchant/golden-hour/offers/{offer_id}/cancel", {}, action)


@router.get("/golden-hour/offers")
def gh_offers(request: Request) -> Any:
    def action(db: Session, sess: m.DemoSession) -> Any:
        deps.require_phase(sess, Phase.P6, Phase.P7, Phase.P8)
        return views.gh_offers_view(db, sess)

    return deps.read(request, action)


# ----------------------------------------------------------------------------- day summary (UC-M09)
@router.get("/day-summary")
def day_summary(request: Request) -> Any:
    def action(db: Session, sess: m.DemoSession) -> Any:
        deps.require_phase(sess, Phase.P8)
        return views.day_summary_view(db, sess)

    return deps.read(request, action)
